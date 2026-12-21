"""Read-only bindings to the research snapshot. Run with CPython 3.13."""
import ast
import csv
import fnmatch
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("SHU_OFF_BASE", HERE.parents[3]))
BANK = BASE / "题库说明"
R = BANK / "逐题验收"
LOCAL = BASE / "领域开发/OFF"
sys.path.extend(map(str, (R / "pkg", R / "deps4")))
import openpyxl
import docx
import pptx
import pymupdf as pdf


def load(path):
    return json.loads(path.read_bytes())


def raw(url):
    return R / "raw" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".bin")


@cache
def catalog():
    result = {}
    for file in BANK.glob("专项题库初版/分领域/办公*/OFF*.csv"):
        with file.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                result[row["题号"]] = row
    return result


def literal(text, name):
    line = text.split(name + " = ", 1)[1]
    return ast.literal_eval(line[:line.index("\n" + line[0].translate(str.maketrans("[{", "]}"))) + 2])


def word(k):
    with zipfile.ZipFile(next(BANK.glob("选题实证/上游快照/WordEval-*.zip"))) as z:
        n = next(n for n in z.namelist() if n.endswith("/atomic/oracle.jsonl"))
        case = next(a for a in map(json.loads, z.open(n)) if a["case_id"] == k[3:])
        return [z.read(n.rsplit("/", 1)[0] + "/" + case[f + "_document"]) for f in ("input", "reference")]


def workspace(r, paths):
    meta = load(R / r["原件"])
    items = {Path(url).name: raw(url) for url in load(R / "extras.json")[r["题号"]]}
    files = {a["filename"]: items[Path(a["stored_relpath"]).name].read_bytes()
             for a in meta["data_manifest"]}
    if len(files) != len(paths):
        raise ValueError("workspace inventory")
    return meta, files


def krama(r):
    case = next(x for x in load(R / r["原件"]) if x["id"] == r["题号"][4:])
    tree = load(BANK / "首轮筛选/复核/证据/trees.json")["KRA"][1]
    root = r["判分入口"].split("/benchmark/")[0] + "/"
    files = {}
    for pattern in case["data_sources"]:
        names = [n for n in tree if n.startswith("data/legal/input/") and fnmatch.fnmatchcase(n, "*/" + pattern)]
        if not names:
            raise ValueError(pattern)
        for n in names:
            files[n.removeprefix("data/legal/input/")] = raw(root + n).read_bytes()
    return case, files


def outcome(r):
    with (R / r["原件"]).open(encoding="utf8", newline="") as f:
        row = next(x for x in csv.DictReader(f) if x["task"].strip() == r["题面或任务说明"].strip())
    result = []
    for line in ast.literal_eval(row["outcome"]):
        call = ast.parse(line, mode="eval").body
        result.append(dict(action=ast.unparse(call.func).split(".")[1],
                           **{v.arg: ast.literal_eval(v.value) for v in call.keywords}))
    return result


def bundle(k):
    """Return prompt, input bytes, output path, private oracle. No candidate code."""
    if k.startswith("DocVQA:"):
        i, item = next((i, x) for i, x in enumerate(load(LOCAL / "docvqa.json")) if str(x["question_id"]) == k.split(":")[1])
        data = (LOCAL / f"doc{i}.jpg").read_bytes()
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.verify()
        return item["question"] + "\nTranscribe only the requested field.", {"scan." + im.format.lower(): data}, "answer.txt", item["answers"]
    r = catalog()[k]
    q = r["题面或任务说明"].replace('\\"', '"')
    paths = [R / p for p in r["附件索引"].split(" | ") if p]
    prefix, key = k.split(":")
    if prefix == "WT":
        url = r["来源"].split("/data/")[0] + "/data/Backward_EnronFuse_v3/"
        start = raw(url + f"workbooks/{key}.xlsx").read_bytes()
        gold = raw(url + f"metadata/ExpectedWorkbook/{key}-File.xlsx").read_bytes()
        q += "\nEdit input.xlsx. Keep the workbook layout and all unrelated cells and formatting. Use live formulas or conditional formatting. "
        q += {"700": "Use E7:F8 and H7:H8. Label the three columns PVR Volume, Avail. After PVR (MMBtu/d), Excess.",
              "1292": "Use row 12 for totals and row 13 for the adjusted total.",
              "2574": "Use conditional formatting on the existing weekly result cells."}[key.split(".")[-1]]
        return q, {"input.xlsx": start}, "answer.xlsx", gold
    if prefix == "WE":
        start, gold = word(k)
        return q + "\nEdit input.docx in place of the original content, preserving all unrelated formatting.", {"input.docx": start}, "answer.docx", gold
    if prefix == "PP":
        gold = (R / ("office5/replay6-short" + key.split("_")[-1] + ".pptx")).read_bytes()
        deck = pptx.Presentation(io.BytesIO(gold))
        if key.endswith("_33"):
            # PPTC replay overlaps the paragraph. Honor the requested right-hand table.
            body, table = list(deck.slides[-1].shapes)[1:]
            body.width = int(deck.slide_width * .5)
            table.left = int(deck.slide_width * .60)
            table.table.columns[0].width = int(deck.slide_width * .35)
            fixed = io.BytesIO()
            deck.save(fixed)
            gold = stable_zip(fixed)
        slide = deck.slides._sldIdLst[-1]
        deck.part.drop_rel(slide.rId)
        deck.slides._sldIdLst.remove(slide)
        buf = io.BytesIO()
        deck.save(buf)
        return q + "\nAppend one slide to input.pptx using its Title and Content layout. Keep the initial slide.", {"input.pptx": stable_zip(buf)}, "answer.pptx", gold
    if prefix == "KRA":
        case, files = krama(r)
        q = case["query"] + "\nReturn JSON with answer (" + case["answer_type"] + ") and sources (array of relative input paths used, include every supplied source)."
        return q, files, "answer.json", dict(answer=case["answer"], sources=sorted(files))
    if prefix == "WB":
        domain = key.split("/")[0]
        file = dict(calendar="calendar_events.csv", email="emails.csv", analytics="analytics_data.csv")[domain]
        q += "\nOffline WorkBench simulation only. Today is 2023-11-29. Never send messages or modify real accounts. Submit a JSON array of simulated actions. Preserve string IDs. "
        q += dict(calendar="Use action delete_event with event_id or update_event with event_id, field and new_value.",
                  email="Use action delete_email with email_id.",
                  analytics="Use action create_plot with time_min and time_max (inclusive YYYY-MM-DD), value_to_plot (total_visits, user_engaged, session_duration_seconds or visits_<source>), plot_type (bar, line, histogram). The simulated tool aggregates daily and plots the requested series.")[domain]
        return q, {file: (LOCAL / file).read_bytes()}, "actions.json", outcome(r)
    if prefix == "WS":
        j, files = workspace(r, paths)
        q = j["task"] + "\nUse the work directory as your desktop and root."
        if key == "cn/388":
            files.pop("generate_pptx.py")
            q += " This directory is the t1 project folder."
        if key == "cn/252":
            q += " This directory is the expense audit folder (费用报销审计)."
        if key.endswith("/154"):
            q += "\nMove originals from templates. Use a Markdown heading and table with one row per file, category, filename and a short description."
            files = {"templates/" + n: b for n, b in files.items()}
        if key == "en/372":
            files = {"Desktop/Logistics Management/Temporary Files/Pending/" + n: b for n, b in files.items()}
            q += "\nUse pending, in_progress, awaiting_approval for Pending Processing, In Progress, Pending Approval. Use temp_pending at root. Log each old/new filename pair on a line, start time and final total, success, failed counts."
        return q, files, j["output_files"][0], j
    q = q.replace("/app/workspace/", "").replace("/root/", "")
    if key == "jpg-ocr-stat":
        urls = load(R / "extras.json")[k]
        files = {"dataset/img/" + Path(u).name: raw(u).read_bytes() for u in urls if u.endswith(".jpg")}
        return q, files, "stat_ocr.xlsx", paths[-3].read_bytes()
    if key == "latex-formula-extraction":
        answer = paths[2].read_text("utf8").split("'EOF'\n")[1].split("\nEOF")[0]
        return q, {"latex_paper.pdf": paths[1].read_bytes()}, "latex_formula_extraction.md", answer.encode()
    if key == "citation-check":
        gold = literal(paths[-1].read_text("utf8"), "EXPECTED_FAKE_CITATIONS")
        return q, {"test.bib": paths[1].read_bytes()}, "answer.json", dict(fake_citations=gold)
    if key == "pdf-excel-diff":
        return q, {n: (LOCAL / n).read_bytes() for n in ("employees_backup.pdf", "employees_current.xlsx")}, "diff_report.json", load(paths[2])
    if key == "paper-anonymizer":
        return q, {f"paper{i}.pdf": paths[i].read_bytes() for i in (1, 2, 3)}, "redacted", literal(paths[4].read_text("utf8"), "REDACT_PATTERNS")
    if key == "edit-pdf":
        return q, {"input/input.pdf": paths[1].read_bytes(), "input/input.txt": paths[2].read_bytes()}, "output/output.pdf", paths[3].read_text("utf8")
    raise KeyError(k)


def stable_zip(buf):
    stable = io.BytesIO()
    with zipfile.ZipFile(buf) as source, zipfile.ZipFile(stable, "w") as dest:
        for n in sorted(source.namelist()):
            dest.writestr(zipfile.ZipInfo(n), source.read(n))
    return stable.getvalue()
