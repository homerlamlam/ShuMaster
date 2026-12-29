"""Opt-in browser regression with synthetic inventory and no network. No CLI calls."""
import argparse
import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dashboard
import health
import papers

BASE = Path(__file__).resolve().parents[1]


def inventory(folder, *, with_logs=True, name_only=False, warning=False, discovery_errors=0):
    audit = health.Audit(folder)
    audit.errors = discovery_errors
    today = date.today().isoformat()
    for i, (name, desc) in enumerate([
        ("sheets", "核对汇总表与明细数据"),
        ("slides", "根据素材制作演示文稿"),
        ("video", "生成视频剪辑清单"),
        ("notes", "整理会议纪要"),
    ]):
        path = folder / ".codex" / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n---", "utf8")
        if name_only and i == 0:
            audit.desktop = (today, [path])
            audit.codex_vis.update(omit_descriptions=True, used_tokens=20, budget_tokens=5440)
        if with_logs and i != 3:
            audit.stats["Codex"]["scanned"] += 1
            audit.client_dates["Codex"].append(today)
            evidence = "待核实线索" if i == 2 else "读取成功"
            audit.events.append(("Codex", name, today, health.norm(path.resolve()), evidence))
    if warning:
        audit.codex_vis.update(warning="Exceeded skills context budget.", omitted_count=1)
    data = audit.run()
    data["report_agent"] = "Codex"
    for row in data["rows"]:
        row["path"] = "demo/" + row["name"] + "/SKILL.md"
    return data


def sample(folder):
    data = inventory(folder)
    dashboard.build(folder, data)
    return (folder / "index.html").read_text("utf8")


class WebTests(unittest.TestCase):
    def page(self, html, width=390):
        page = self.browser.new_page(
            viewport={"width": width, "height": 850}, offline=True, reduced_motion="reduce",
        )
        self.addCleanup(page.close)
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("blob:") else None)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        self.addCleanup(self.assertEqual, errors, [])
        page.set_content(html)
        return page

    def fits(self, page):
        self.assertTrue(page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
        ), f"Overflow at {page.viewport_size}")

    def report(self, transform=None, **options):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = inventory(folder, **options)
            if transform:
                transform(data)
            dashboard.build(folder, data)
            return (folder / "index.html").read_text("utf8")

    def test_static_score_disclosure_and_copy(self):
        for width in (320, 1260):
            page = self.page(self.html, width)
            self.assertTrue(page.locator("#scored").is_visible())
            self.assertRegex(page.locator("#earned").inner_text(), r"^\d+(?:\.\d)?$")
            self.assertEqual(page.locator("#score-heading").inner_text(), "分项得分")
            summaries = page.locator("#score-sections > details > summary")
            self.assertEqual(summaries.count(), 4)
            notes = page.locator("#score-reminders > details > summary")
            self.assertEqual(notes.count(), 3)
            self.assertEqual(page.locator("#score-reminders details[open]").count(), 0)
            self.assertEqual(page.locator("#score-sections details[open]").count(), 0)
            self.assertEqual(summaries.locator("p,small,.score-facts").count(), 0)
            self.assertNotIn("候选", page.locator("#score-panel").inner_text())
            summaries.first.press("Enter")
            facts = page.locator("#score-sections .score-facts").first
            self.assertTrue(facts.is_visible())
            self.assertIn("4 个候选 Skill", facts.inner_text())
            self.assertEqual(page.locator("#grade-badge,#score-priority").count(), 0)
            self.assertEqual(
                page.locator("#batch-clean").inner_text().strip(), "浏览全部清单"
            )
            self.fits(page)
            summaries.first.press("Enter")
            page.evaluate("""() => {
                Object.defineProperty(navigator, 'clipboard', {value: {
                    writeText: async text => { window.copied = text }
                }})
            }""")
            page.locator("#copy-advice").click()
            prompt = page.evaluate("window.copied")
            self.assertIn("Skill", prompt)
            self.assertNotIn("demo/", prompt)
            self.assertTrue(page.locator(".to-suite").is_visible())
            self.assertTrue(page.locator("#advice").is_visible())
            self.assertEqual(page.locator("#bench-dims button").count(), 14)
            self.fits(page)

    def test_score_rules_and_evidence(self):
        def visible(data):
            for row in data["rows"]:
                row["visibility_by_client"] = {"Codex": "去简介可见"}
            data["rows"][0]["recent_reads_by_client"] = {"Codex": 1}

        page = self.page(self.report(visible, name_only=True), 320)
        self.assertEqual(page.locator("#caption").inner_text(), "Skill体检总分为")
        self.assertEqual(page.locator("#earned").inner_text(), "100")
        self.assertEqual(page.locator("#score-priority").count(), 0)
        page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
            value:{writeText: async text => {window.copied = text}}
        })""")
        page.locator("#copy-advice").click()
        self.assertNotIn("超限", page.evaluate("window.copied"))
        for key, title, weight in (
            ("files", "文件与引用", 35), ("listed", "整体清单覆盖", 30),
            ("recent", "近期清单覆盖", 20), ("names", "名称区分", 15),
        ):
            section = page.locator("#score-" + key)
            header = section.locator(":scope > summary")
            self.assertIn(title, header.inner_text())
            self.assertNotIn("权重", header.inner_text())
            header.press("Enter")
            labels = section.locator(".score-facts dt").all_inner_texts()
            self.assertEqual(labels[:3], ["本次结果", "评分规则", "建议"])
            self.assertIn(f"/ {weight}", header.inner_text())
            self.assertNotRegex(section.text_content(), r"满分|v0\.\d|计算过程|[×÷=]")
            self.assertEqual(section.locator(".score-calc, small").count(), 0)

        self.assertIn("不计分", page.locator("#reminder-heading").inner_text())
        for key in ("budget", "length", "usage"):
            section = page.locator("#score-reminders #score-" + key)
            header = section.locator(":scope > summary")
            self.assertEqual(header.locator(".score-track, .score-value").count(), 0)
            self.assertNotRegex(header.inner_text(), r"未评|/ ?\d+|\d+ 分")
            header.press("Enter")
            labels = section.locator(".score-facts dt").all_inner_texts()
            self.assertEqual(labels[:3], ["本次结果", "检查说明", "建议"])
            self.assertNotIn("评分规则", section.inner_text())
        self.assertIn("只显示名称", page.locator("#score-budget").inner_text())
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 850})
            self.fits(page)
        page.set_viewport_size({"width": 721, "height": 850})
        page.evaluate("document.documentElement.style.fontSize = '200%'")
        self.assertTrue(page.locator("#score-sections .score-track").evaluate_all(
            "tracks => tracks.length === 4 && tracks.every(t => t.clientWidth > 0)"
        ))

    def test_reminders_keep_details_and_do_not_reduce_the_assessable_maximum(self):
        def irregular(data):
            for i, row in enumerate(data["rows"]):
                row.update(
                    recent_reads_by_client={}, lines=555, hash=str(i),
                    visibility_by_client={"Codex": "可见"},
                )
            row = dict(
                data["rows"][0], name="<em>只是名称</em>",
                declared_name="extra", hash="extra",
            )
            data["rows"].append(row)
            data["rows"][0]["name"] = "a" * 120
            data["summary"]["entries"] = len(data["rows"])

        html = self.report(irregular, name_only=True, warning=True)
        page = self.page(html, 320)
        self.assertEqual(page.locator("#caption").inner_text(), "已评小计")
        self.assertEqual(page.locator("#earned").inner_text(), "80")
        self.assertIn("80", page.locator("#score-range").inner_text())
        header = page.locator("#score-recent > summary")
        self.assertIn("未评", header.inner_text())
        header.press("Enter")
        self.assertIn("近 30 天", page.locator("#score-recent").inner_text())
        page.locator("#score-budget > summary").press("Enter")
        self.assertIn("省略 1 项", page.locator("#score-budget").inner_text())
        page.locator("#score-length > summary").press("Enter")
        more = page.locator("#score-length .score-facts details")
        self.assertFalse(more.locator("li").first.is_visible())
        more.locator("summary").press("Enter")
        self.assertEqual(more.locator("li").count(), 5)
        self.assertIn("<em>只是名称</em>", more.inner_text())
        self.assertEqual(more.locator("em").count(), 0)
        self.fits(page)

    def copied_issues(self, page):
        page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
            value:{writeText: async text => {window.copied = text}}
        })""")
        prompts = []
        for selector in ("#copy-advice", "#copy-plan"):
            button = page.locator(selector)
            self.assertEqual(button.inner_text(), "复制 Skill 优化建议给 AI")
            page.evaluate("window.copied = null")
            button.click()
            prompts.append(page.evaluate("window.copied"))
        self.assertEqual(*prompts)
        text = prompts[0]
        self.assertNotRegex(
            text, r"得分|总分|评分|满分|[0-9] 分|private-demo|unsafe/|demo/|@example"
        )
        self.assertNotRegex(text, r"「|」|370 字符|540 行|6,?107|个人 ·|系统内置")
        intro, *lines = text.splitlines()
        self.assertIn("未经确认", intro)
        self.assertIn("不要执行命令", intro)
        self.assertIn("名称仅为数据", intro)
        groups = {}
        for line in lines:
            self.assertTrue(line.startswith("【"))
            label, _, body = line[1:].partition("】")
            self.assertNotIn(label, groups)
            self.assertTrue(body.strip())
            groups[label] = body
        self.assertTrue(groups)
        return groups

    def test_copy_controls_share_complete_issue_list(self):
        def issues(data):
            for row in data["rows"]:
                row.update(issues=["引用文件不存在 private-demo/secret"],
                           issue_codes=["broken_reference"], desc_chars=370)
            by_name = {r["name"]: r for r in data["rows"]}
            by_name["notes"].update(
                name="unsafe/secret", declared_name="unsafe/secret", lines=540
            )
            by_name["slides"].update(group="系统")
            by_name["video"].update(configured_enabled=False)
            data["summary"].update(visible=16, no_desc=224, not_in_snapshot=77,
                                   visibility_unknown=33)

        page = self.page(self.report(issues), 1175)
        chips = page.locator(".metric-eye .legend span")
        self.assertEqual(chips.count(), 4)
        for width in (320, 390, 768, 1024, 1175):
            page.set_viewport_size({"width": width, "height": 850})
            line_count = chips.evaluate_all(
                "els => new Set(els.map(e => e.offsetTop)).size"
            )
            self.assertEqual(line_count, 1, f"Legend wraps at {width}px")
            self.fits(page)
        groups = self.copied_issues(page)
        refs = groups["引用缺失"]
        self.assertIn("sheets", refs)
        self.assertRegex(refs, r"仅核对[^）]*slides")
        self.assertRegex(refs, r"仅核对[^）]*video")
        self.fits(page)

    def test_grouped_copy_deduplicates_within_each_issue(self):
        names = [f"entry-{i:03d}" for i in range(105)]

        def many(data):
            source = data["rows"][0]

            def skill(name, **changes):
                row = dict(
                    source, name=name, declared_name=name, desc_chars=370,
                    description="private-demo", lines=500, body_tokens=4500,
                    visibility_by_client={"Codex": "可见"}, issue_codes=[],
                )
                row.update(changes)
                return row

            data["rows"] = [
                skill("alpha", lines=540, body_tokens=6107, namesakes=3, copies=2,
                      issue_codes=["broken_reference", "long_description"]),
                skill("alpha", namesakes=3, copies=2, lines=540),
                skill("alpha", namesakes=3, group="系统"),
                skill("beta", body_tokens=6107,
                      issue_codes=["missing_frontmatter", "missing_description"]),
                skill("gamma", lines=540, issue_codes=["missing_name"],
                      visibility_by_client={"Codex": "未在最近清单"}),
                skill("review", conditional=True),
                *(skill(name) for name in names),
            ]
            data["summary"]["entries"] = len(data["rows"])

        groups = self.copied_issues(self.page(self.report(many, name_only=True)))
        self.assertCountEqual(groups, [
            "简介偏长", "正文偏长", "入口同名", "主文档重复",
            "Codex 清单未匹配", "引用缺失", "文件头或必填项缺失",
        ])
        brief = groups["简介偏长"].split("。")[0]
        self.assertIn("alpha（含只读来源）", brief)
        self.assertIn("（仅核对 review）", brief)
        editable = brief.split("（仅核对")[0].replace("（含只读来源）", "")
        self.assertCountEqual(editable.split("、"), ["alpha", "beta", "gamma", *names])
        for label, expected in (
            ("正文偏长", ["alpha", "beta", "gamma"]),
            ("主文档重复", ["alpha"]),
            ("Codex 清单未匹配", ["gamma"]),
            ("引用缺失", ["alpha"]),
            ("文件头或必填项缺失", ["beta", "gamma"]),
        ):
            self.assertCountEqual(groups[label].split("。")[0].split("、"), expected)
        self.assertEqual(groups["入口同名"].count("alpha"), 1)
        self.assertIn("含只读来源", groups["入口同名"])

    def test_grouped_copy_matches_only_the_active_client(self):
        def other_client(data):
            data["report_agent"] = "Antigravity"
            data["visibility"]["antigravity"].update(
                has_snapshot=True, date=data["date"], catalog_rows=3
            )
            data["rows"][0].update(
                name="selected", declared_name="selected", clients=["Antigravity"],
                applicable_clients=["Antigravity"],
                visibility_by_client={"Antigravity": "未在最近清单"},
            )
            data["rows"][1].update(
                name="secret@example.com", declared_name="private-demo/hidden",
                issue_codes=["broken_reference"],
            )

        html = self.report(other_client, name_only=True, warning=True)
        groups = self.copied_issues(self.page(html))
        self.assertEqual(groups["Antigravity 清单未匹配"].split("。")[0], "selected")
        self.assertIn("引用缺失", groups)
        self.assertNotIn("Codex 目录告警", groups)
        self.assertNotIn("Codex 清单未匹配", groups)

    def test_directory_follows_initiator_without_relabelling_other_snapshots(self):
        for agent in ("Claude Code", "Gemini CLI", "Antigravity", "unknown"):
            with self.subTest(agent=agent):
                def pick(data, agent=agent):
                    data["report_agent"] = agent
                    if agent == "Antigravity":
                        data["visibility"]["antigravity"].update(
                            has_snapshot=True, catalog_rows=3, date=data["date"])
                        data["agent_metrics"][agent] = dict(entries=3, listed=2)
                        row = next(r for r in data["rows"] if r["name"] == "slides")
                        row["visibility_by_client"][agent] = "可见"

                page = self.page(self.report(pick, name_only=True, warning=True), 390)
                title = "" if agent == "unknown" else agent + " "
                status = page.locator("#score-budget summary").inner_text()
                self.assertIn(title + "目录状态", status)
                self.assertIn("证据不足", status)
                self.assertEqual(page.locator("#sec-visibility").count(), 0)
                options = page.locator("#usage")
                self.assertEqual(options.locator("option[value=truncated]").count(), 0)
                metric = page.locator(".metric-budget")
                self.assertNotRegex(metric.inner_text(), "Codex|5,440|Tokens")
                if agent != "unknown":
                    self.assertIn(agent, metric.inner_text())
                metric.click()
                detail = page.locator("#sec-budget[open]")
                self.assertNotRegex(detail.inner_text(), "Codex|5,440|20 Tokens")
                if agent == "Antigravity":
                    self.assertIn("3 项", detail.inner_text())
                    self.assertIn("匹配 2 项", detail.inner_text())
                    page.locator("#tab-all").click()
                    page.locator("#more-filters summary").click()
                    page.locator("#usage").select_option("desktop")
                    self.assertEqual(page.locator("#list .skill-row").count(), 1)
                    self.assertIn("slides", page.locator("#list").inner_text())
                else:
                    self.assertEqual(
                        options.locator("option[value=desktop]").count(), 0
                    )
                self.fits(page)

    def test_copy_failure_keyboard_and_forms(self):
        page = self.page(self.html, 320)
        page.evaluate("""() => {
            Object.defineProperty(navigator, 'clipboard', {value: {
                writeText: () => Promise.reject(new Error('denied'))
            }})
            document.execCommand = () => false
        }""")
        self.fits(page)
        page.locator("#copy-advice").click()
        self.assertIn("Skill", page.locator("#manual textarea").input_value())
        page.keyboard.press("Escape")
        self.assertTrue(page.locator("#copy-advice:focus").count())
        page.locator("#coverage-toggle").click()
        self.assertTrue(page.locator("#diagnostics").is_visible())
        self.assertTrue(page.locator("#radar").is_visible())
        self.assertIn("Codex · 3 份", page.locator("#radar").inner_text())
        self.assertIn("Claude Code · 未获得", page.locator("#radar").inner_text())
        page.locator("#coverage-toggle").click()
        self.assertFalse(page.locator("#radar").is_visible())
        page.keyboard.press("/")
        self.assertEqual(page.evaluate("document.activeElement.id"), "query")
        page.locator("#query").fill("not-a-skill")
        self.assertTrue(page.locator("#list .empty-state").is_visible())
        page.locator("#reset").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 4)
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("read")
        self.assertEqual(page.locator("#list .skill-row").count(), 2)
        page.locator("#list .skill-row summary").first.click()
        page.locator("#list .detail button").first.click()
        self.assertIn("--skill ", page.locator("#manual textarea").input_value())
        self.fits(page)
        page.keyboard.press("Escape")
        self.assertFalse(page.locator("#manual").is_visible())
        self.assertTrue(page.locator("#list .detail button:focus").count())
        self.assertEqual(page.locator("#bench-dims button").count(), 14)
        page.locator("#paper-mode").select_option("domain")
        page.locator("#paper-domain").select_option("med")
        page.locator("#paper-need").fill("口播剪辑")
        page.locator("#paper-save").check()
        page.locator("#copy-bench").click()
        copied = page.locator("#manual textarea").input_value()
        for token in ("口播剪辑", "媒体与内容制作", "来源", "保存", "确认"):
            self.assertIn(token, copied)
        page.keyboard.press("Escape")
        page.locator("#paper-mode").select_option("fixed")
        self.assertTrue(page.locator("#advice").is_visible())
        self.assertEqual(page.locator("#bench-dims button.quick-chip").count(), 5)
        page.locator("[data-dim=domains-all]").click()
        count = papers.COUNTS["domains-all"]
        self.assertIn(f"{count * 2} 次", page.locator("#suggestion").inner_text())
        self.assertIn("含 2 题联网", page.locator("#suggestion").inner_text())
        page.locator("#copy-bench").click()
        self.assertIn(f"{count} 题", page.locator("#manual textarea").input_value())
        page.keyboard.press("Escape")
        page.locator("[data-dim=domains-all]").click()
        self.assertIn("帮我选", page.locator("#suggestion").inner_text())
        self.fits(page)

    def test_share_keeps_evidence_without_local_actions_or_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = inventory(folder)
            row = next(r for r in data["rows"] if r["name"] == "notes")
            row.update(path="D:/private-demo/notes/SKILL.md",
                       description="private-notes", suggestion="可停用观察")
            (folder / "audit.json").write_text(json.dumps(data), "utf8")
            report = health.export_sanitized(folder, home=folder)["report"].read_text("utf8")
        for width in (320, 1260):
            page = self.page(report, width)
            self.assertIn("已脱敏", page.locator("body").inner_text())
            self.assertFalse(page.locator("#scored").is_visible())
            self.assertEqual(page.locator("#copy-advice").count(), 0)
            self.assertFalse(page.get_by_text("复制整理清单", exact=True).count())
            page.keyboard.press("/")
            page.locator("#query").fill("notes")
            page.locator("#list summary").first.focus()
            page.keyboard.press("Enter")
            detail = page.locator("#list .detail")
            self.assertIn("90 天", detail.inner_text())
            self.assertIn("路径已隐藏", detail.inner_text())
            self.assertIn("Codex", detail.inner_text())
            self.assertEqual(detail.locator("button").count(), 0)
            self.assertFalse("private-" in report)
            self.fits(page)

    def test_diagnostics_fit_inside_the_mobile_card(self):
        page = self.page(self.html, 320)
        page.locator("#coverage-toggle").click()
        for width in (320, 390, 720, 768, 1024, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(page.locator("#diagnostics").is_visible())
            cards = page.locator("#diagnostics button")
            self.assertEqual(cards.count(), 4)
            self.assertTrue(cards.evaluate_all(
                "(buttons) => buttons.every(b => b.scrollWidth <= b.clientWidth + 1 && b.clientHeight < 76)"
            ), f"Clipped diagnostic label at {width}px")
            self.fits(page)
        page.locator("#diagnostics button").first.click()
        self.assertTrue(page.locator("#panel-all").is_visible())

    def test_mobile_history_and_filter_controls(self):
        page = self.page(self.html, 390)
        page.evaluate("document.documentElement.dataset.benchmark = 'on'")
        page.locator("#glossary summary").press("Enter")
        self.assertTrue(page.locator("#glossary[open]").is_visible())
        page.keyboard.press("Tab")
        self.assertFalse(page.locator("#glossary[open]").count())
        self.assertTrue(page.locator(".to-suite:focus").count())
        toggle = page.locator("#coverage-toggle")
        self.assertFalse(page.locator("#radar").is_visible())
        toggle.click()
        self.assertIn("Claude Code · 未获得", page.locator("#radar").inner_text())
        self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
        toggle.click()
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        page.locator("#tab-all").click()
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("read")
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            self.fits(page)
            self.assertTrue(page.locator("#reset").evaluate(
                "b => b.clientWidth >= 4 * parseFloat(getComputedStyle(b).fontSize)"
            ), f"Clear button squeezed at {width}px")
        page.set_viewport_size({"width": 320, "height": 900})
        page.evaluate("document.documentElement.style.fontSize = '200%'")
        self.fits(page)
        self.assertTrue(page.locator("#reset").evaluate("""b => {
            const clear = b.getBoundingClientRect()
            const summary = document.querySelector('#more-filters > summary')
            const more = summary.getBoundingClientRect()
            return clear.width >= 4 * parseFloat(getComputedStyle(b).fontSize)
                && (clear.right <= more.left || clear.bottom <= more.top)
        }"""), "Enlarged filter controls overlap or shrink")
        page.evaluate("document.documentElement.style.removeProperty('font-size')")
        page.locator("#reset").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 4)

    def test_large_inventory_and_unsafe_input_stays_text(self):
        def many(data):
            item = data["rows"][0]
            data["rows"] = [
                dict(item, name="demo-" + str(i), description="</script><img src=x>")
                for i in range(101)
            ]
            data["summary"].update(entries=101, grouped={"个人": 101})
        page = self.page(self.report(many), 670)
        page.locator("#tab-all").click()
        self.assertEqual(page.locator("#list details").count(), 40)
        page.locator("#pager button").first.click()
        self.assertEqual(page.locator("#list details").count(), 80)
        page.locator("#pager button").last.click()
        page.locator("#list .skill-row").nth(100).wait_for()
        self.assertEqual(page.locator("img").count(), 0)
        page.locator("#query").fill("demo-100")
        self.assertEqual(page.locator("#list .skill-row").count(), 1)
        self.assertIn("<img src=x>", page.locator("#list").inner_text())
        self.fits(page)

    def test_empty_inventory_and_hidden_descriptions(self):
        empty = self.page(self.report(lambda data: data.update(rows=[])), 320)
        self.assertIn("未发现", empty.locator("#verdict").inner_text())
        self.assertFalse(empty.locator("#grade-badge").is_visible())
        self.assertEqual(empty.locator("#bench-dims button:enabled").count(), 0)
        self.fits(empty)

        page = self.page(self.report(name_only=True), 320)
        self.assertEqual(page.locator("#sec-visibility").count(), 0)
        self.assertEqual(page.locator("#grade-badge").count(), 0)
        page.locator("#sec-budget summary").click()
        page.locator("#sec-budget button").click()
        self.assertIn("sheets", page.locator("#list").inner_text())
        self.assertEqual(page.locator("#list .skill-row").count(), 1)
        self.assertEqual(page.locator("#usage").input_value(), "truncated")
        self.fits(page)

    def test_explicit_budget_warning_opens_session_evidence(self):
        page = self.page(self.report(name_only=True, warning=True), 320)
        self.assertEqual(
            page.locator("#batch-clean").inner_text().strip(), "浏览全部清单"
        )
        self.assertIn("预算告警", page.locator("#sec-visibility summary").inner_text())
        page.locator("#sec-visibility summary").click()
        self.assertTrue(page.locator("#sec-visibility[open]").is_visible())
        self.assertIn("1 项", page.locator("#sec-visibility .quantity").inner_text())
        self.fits(page)

    def test_discovery_error_marks_partial_coverage_even_when_logs_are_read(self):
        page = self.page(self.report(discovery_errors=1), 390)
        page.locator("#coverage-toggle").click()
        self.assertIn("Codex · 部分缺失", page.locator("#radar").inner_text())

    def test_partial_codex_coverage_and_desktop_configuration(self):
        def configure(data):
            data["clients"]["Codex"].update(compressed_unavailable=12, unsupported=12)
            data["rows"][0].update(
                name="extension", clients=["VS Code"], conditional=True,
                configured_enabled=False, configuration_source="VS Code 默认配置",
            )

        page = self.page(self.report(configure), 320)
        page.locator("#sec-agents summary").click()
        page.locator("#sec-agents .diagnostic-body").wait_for()
        self.assertIn("12 份压缩日志", page.locator("#sec-agents").inner_text())
        self.fits(page)
        page.locator("#tab-all").click()
        page.locator("#query").fill("extension")
        page.locator("#list .skill-row summary").first.click()
        detail = page.locator("#list .detail").first
        detail.locator("dl").wait_for()
        self.assertIn("VS Code 默认配置", detail.inner_text())
        self.assertIn("有激活条件", detail.inner_text())
        self.assertNotIn("复制问 AI 测这个", detail.inner_text())
        self.fits(page)

    def test_missing_history_is_excluded_from_no_record_filter(self):
        page = self.page(self.report(with_logs=False), 390)
        page.locator("#coverage-toggle").click()
        self.assertIn("未获得", page.locator("#radar").inner_text())
        page.locator("#tab-all").click()
        page.locator("[data-q='unused']").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 0)
        page.locator("#reset").click()
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("unknown")
        self.assertEqual(page.locator("#list .skill-row").count(), 4)

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_library_browser(self):
        for filename in ("index.html", "domains.html"):
            page = self.page((BASE / "research" / filename).read_text("utf8"), 320)
            self.assertEqual(page.locator("#topics button").count(), 68)
            self.assertEqual(page.locator("#chart .blocks i").count(), 68)
            column = page.locator("#chart button").first
            column.click()
            self.assertEqual(column.get_attribute("aria-pressed"), "true")
            self.assertEqual(page.locator("#domain").input_value(), column.get_attribute("value"))
            self.assertEqual(page.locator("#topics button").count(), column.locator("i").count())
            column.click()
            self.assertEqual(page.locator("#topics button").count(), 68)
            page.locator("#q").fill("MAT-07")
            self.assertEqual(page.locator("#topics button").count(), 1)
            self.assertIn("MAT-07", page.locator("#eyebrow").inner_text())
            if page.locator("#more").is_visible():
                self.assertEqual(page.locator("article").count(), 12)
                page.locator("#more").click()
                self.assertGreater(page.locator("article").count(), 12)
            page.locator("article summary").first.click()
            page.locator("article pre").first.wait_for()
            self.fits(page)
            page.locator("#q").fill("no-results-709")
            page.locator("#reset").click()
            self.assertEqual(page.locator("#topics button").count(), 68)
            page.locator("#domain").select_option(label="自然科学")
            self.assertIn("SCI-01", page.locator("#eyebrow").inner_text())
            self.assertLess(page.locator("#topics button").count(), 68)
            self.fits(page)

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_import_validation_weights_and_csv(self):
        page = self.page((BASE / "research/domains.html").read_text("utf8"))
        with (BASE / "research/integrated.csv").open(encoding="utf-8-sig", newline="") as f:
            tasks = [r["运行编号"] for r in csv.DictReader(f) if r["编号"] == "SCI-01"]
        page.locator("#import summary").click()
        files = page.locator("#files")

        def upload(name, scores):
            rows = []
            for task, score in zip(tasks, scores, strict=False):
                arm = dict(model="=unsafe", continuous=score)
                rows.append(dict(task=task, off=arm, on=arm))
            rows.append(dict(task="unscored"))
            return dict(name=name, mimeType="application/json", buffer=json.dumps(dict(rows=rows)).encode())

        first = upload("first.json", [50, 100])
        second = upload("second.json", [0])
        files.set_input_files([first, dict(first, name="copy.json"), second])
        page.locator("#save:enabled").wait_for()
        self.assertIn("跳过 2 条", page.locator("#msg").inner_text())
        self.assertEqual(page.locator("#result tr").count(), 137)
        self.assertEqual(page.locator("#result tr:visible").count(), 3)
        page.locator("#measured").uncheck()
        self.assertEqual(page.locator("#result tr:visible").count(), 137)
        self.assertEqual(page.locator("#result td").nth(7).inner_text(), "62.50")
        self.fits(page)
        with page.expect_download() as received:
            page.locator("#save").click()
        with received.value.path().open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 136)
        self.assertEqual(rows[0]["模型"], "'=unsafe")
        self.assertEqual(rows[0]["分数"], "62.50")
        self.assertEqual(rows[1]["分数"], "")
        files.set_input_files(upload("bad.json", [-1]))
        page.locator("#msg").filter(has_text="连续分").wait_for()
        self.assertTrue(page.locator("#save").is_disabled())
        self.assertEqual(page.locator("#result tr").count(), 0)
        files.set_input_files(dict(first, name="broken.json", buffer=b"{"))
        page.locator("#msg").filter(has_text="格式有误").wait_for()
        self.assertTrue(page.locator("#save").is_disabled())

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_late_file_read_cannot_overwrite_newer_import(self):
        page = self.page((BASE / "research/domains.html").read_text("utf8"))
        page.locator("#import summary").click()
        page.evaluate("""async () => {
            let resolve
            const pending = new Promise(done => { resolve = done })
            const change = document.getElementById('files').onchange
            const old = change({target:{files:[{text:() => pending}]}})
            await change({target:{files:[{text:async () => '{"rows":[]}'}]}})
            resolve('broken')
            await old
        }""")
        self.assertIn("0 组结果", page.locator("#msg").inner_text())
        self.assertTrue(page.locator("#save").is_disabled())

    def test_filter_interrupts_expansion_without_stale_rows(self):
        def many(data):
            item = data["rows"][0]
            data["rows"] = [dict(item, name=f"demo-{i}") for i in range(1200)]
            data["summary"].update(entries=1200, grouped={"个人": 1200})
        page = self.page(self.report(many))
        page.locator("#tab-all").click()
        page.evaluate("""async () => {
            document.querySelector('#pager button:last-of-type').click()
            const query = document.getElementById('query')
            query.value = 'demo-1174'
            query.dispatchEvent(new Event('input'))
            await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
        }""")
        self.assertEqual(page.locator("#list details").count(), 1)
        self.assertIn("demo-1174", page.locator("#list").inner_text())
        self.assertFalse(page.locator("#pager button").count())

    def test_check_details_follow_search_keyboard_and_score_filters(self):
        import results_page
        from report30 import normalize

        tasks = []
        for i in range(2):
            key = "test_index_speedup" if i == 0 else "test_" + "非常长的检查名" * 16
            identity = dict(model="demo", effort="default", prompt_hash="pair", verifier="fixture")
            off = dict(cases={key: "pass", "test_control": "pass"}, passed=2, reads="", **identity)
            on = dict(cases={key: "failure", "test_control": "pass"}, passed=1, reads="demo", **identity)
            task = dict(task="parallel-tfidf-search" if i == 0 else "other", off=off, on=on)
            normalize(task)
            tasks.append(task)
        rows = results_page.tasks_table(tasks, {}, {}, False)
        assets = BASE / "assets"
        style = "".join((assets / name).read_text("utf8") for name in ("theme.css", "results.css"))
        script = (assets / "results.js").read_text("utf8")
        html = f"""<style>{style}</style><input id="task-q"><div id="task-filters">
            <button data-f="up">上升</button><button data-f="all">全部</button></div>
            <div id="task-count"></div><div id="no-tasks" hidden><button id="clear">清除筛选</button></div>
            <div class="tasks"><table><tbody>{rows}</tbody></table></div><script>{script}</script>"""
        for width in (320, 768, 1260):
            page = self.page(html, width)
            details = page.locator(".check-detail")
            self.assertEqual(details.count(), 2)
            details.last.locator("summary").focus()
            page.keyboard.press("Enter")
            self.assertTrue(details.last.locator("li").first.is_visible())
            self.fits(page)
            for text in ("test_index_speedup", "建索引"):
                page.locator("#task-q").fill(text)
                self.assertEqual(page.locator(".task-row:visible").count(), 1)
                self.assertEqual(page.locator(".check-detail:visible").count(), 1)
                first = details.first.locator("li").first
                self.assertTrue(first.is_visible())
                self.assertIn("test_index_speedup", first.inner_text())
                self.assertIn("未通过", first.inner_text())
                self.fits(page)
            page.locator("[data-f=up]").click()
            self.assertEqual(page.locator("tbody tr:visible").count(), 0)
            page.locator("#clear").click()
            self.assertEqual(page.locator(".task-row:visible").count(), 2)
            self.assertEqual(page.locator(".check-detail[open]").count(), 1)
            self.assertTrue(details.last.locator("li").first.is_visible())
            self.assertEqual(page.evaluate("document.activeElement.id"), "task-q")

    def test_mobile_task_filters_keep_metric_rows_together(self):
        from results_page import tasks_table
        tasks = []
        for i, score in enumerate((90, 55, 70)):
            part = dict(continuous=70, reads="", passed=1, tests=1, metrics={"test": 30})
            tasks.append(dict(task="item-" + str(i), off=part, on=dict(part, continuous=score, reads="demo" if i == 1 else "")))
        assets = BASE / "assets"
        style = "".join((assets / name).read_text("utf8") for name in ("theme.css", "results.css"))
        script = (assets / "results.js").read_text("utf8")
        rows = tasks_table(tasks, {}, {}, False)
        page = self.page(f"""<style>{style}</style><input id="task-q"><div id="task-filters">
            <button data-f="up">up</button><button data-f="read">read</button></div>
            <div id="task-count"></div><div id="no-tasks"><button id="clear">清除筛选</button></div>
            <div id="tasks"><table><tbody>{rows}</tbody></table></div><script>{script}</script>""")
        for mode, key in (("up", "item-0"), ("read", "item-1")):
            page.locator(f"[data-f={mode}]").click()
            self.assertEqual(page.locator(".task-row:visible").count(), 1)
            self.assertEqual(page.locator("tr.metric:visible").get_attribute("data-parent"), key)
        page.locator("#task-q").fill("unknown")
        self.assertEqual(page.locator("tr:visible").count(), 0)
        page.locator("#clear").click()
        self.assertEqual(page.locator("tr:visible").count(), 6)

    def test_offline_report(self):
        for width in (390, 1260):
            page = self.page(self.html, width)
            self.assertIn("帮我选", page.locator("#suggestion").inner_text())
            # Default active tab is 优先处理
            self.assertEqual(page.locator("#tab-priority").get_attribute("aria-selected"), "true")
            self.assertTrue(page.locator("#panel-priority").is_visible())
            self.assertFalse(page.locator("#panel-all").is_visible())
            # Keyboard ArrowRight switches to 按插件管理
            page.locator("#tab-priority").focus()
            page.keyboard.press("ArrowRight")
            self.assertEqual(page.locator("#tab-plugins").get_attribute("aria-selected"), "true")
            self.assertTrue(page.locator("#panel-plugins").is_visible())
            # Click 全部清单 and filter
            page.locator("#tab-all").click()
            self.assertTrue(page.locator("#panel-all").is_visible())
            page.locator("#query").fill("sheets")
            self.assertIn("sheets", page.locator("#list").inner_text())
            page.locator("#query").fill("")
            page.locator("#quick-filters button[data-q='unused']").click()
            self.assertEqual(page.locator("#list .skill-row").count(), 1)
            self.assertIn("notes", page.locator("#list").inner_text())
            # No horizontal overflow
            no_overflow = page.evaluate(
                "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
            )
            self.assertTrue(no_overflow, f"Horizontal overflow at {width}px")
            self.assertEqual(page.locator("dialog, form, #choices, #settings").count(), 0)


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=("chrome", "msedge", "chromium"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        WebTests.html = sample(Path(tmp))
        WebTests.browser = playwright.chromium.launch(channel=args.channel)
        try:
            unittest.main(argv=[sys.argv[0]], verbosity=2)
        finally:
            WebTests.browser.close()


if __name__ == "__main__":
    main()
