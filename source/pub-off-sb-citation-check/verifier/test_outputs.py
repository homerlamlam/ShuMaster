import base64
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path


REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _encode(g):
    return g if isinstance(g, bytes) else json.dumps(g, ensure_ascii=False, sort_keys=True).encode()


def _unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("duplicate key")
    return d


def _xml(node):
    from lxml import etree as ET
    name = ET.QName(node).localname
    attrs = sorted((k, v) for k, v in node.attrib.items() if not ET.QName(k).localname.startswith("rsid"))
    return (node.tag, attrs, node.text or "", [_xml(x) for x in node if isinstance(x.tag, str) and ET.QName(x).localname not in ("proofErr", "lastRenderedPageBreak")])


def _package(data):
    from lxml import etree as ET
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if len(set(names)) != len(names) or sum(i.file_size for i in z.infolist()) > 100_000_000:
            raise ValueError("package")
        parts = {}
        for n in names:
            if n.endswith("/"):
                continue
            b = z.read(n)
            if n.endswith((".xml", ".rels")):
                node = ET.fromstring(b, parser=ET.XMLParser(resolve_entities=False, no_network=True))
                if n.startswith("word/") and n.endswith(".xml"):
                    parts[n] = _xml(node)
                elif n.endswith(".rels"):
                    parts[n] = sorted((x.get("Type"), x.get("TargetMode", ""), x.get("Target")) for x in node)
                elif n.startswith("customXml/"):
                    parts[n] = _xml(node)
            else:
                parts[n] = hashlib.sha256(b).digest()
        return parts


def _document(b):
    import docx
    docx.Document(io.BytesIO(b))
    return _package(b)


def _receipt(b):
    import openpyxl
    _package(b)
    w = openpyxl.load_workbook(io.BytesIO(b))
    s = w.active
    assert w.sheetnames == ["results"] and s.max_column == 3 and s.max_row <= 100 and s.sheet_state == "visible"
    return list(s.values)


def _form(b):
    import pymupdf as pdf
    with pdf.open(stream=b, filetype="pdf") as d:
        assert len(d) == 1 and not d.is_repaired and not d.embfile_count()
        p = d[0]
        return p.rect, sorted((w[4], round(w[0]), round(w[1])) for w in p.get_text("words")), p.get_pixmap().digest


def _form_oracle(files, script):
    code = script.split("<<'PY'\n")[1].split("\nPY\n")[0]
    with tempfile.TemporaryDirectory() as td:
        paths = [Path(td) / n for n in ("input.pdf", "input.txt", "out.pdf")]
        for p, data in zip(paths, files.values()):
            p.write_bytes(data)
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, *paths], check=True, capture_output=True, cwd=td, timeout=30)
        return paths[-1].read_bytes()


def _workbench(actions, files):
    rows = list(csv.DictReader(io.StringIO(next(iter(files.values())).decode("utf8"))))
    results = []
    for a in actions:
        if a["action"] == "create_plot":
            daily = {}
            for row in rows:
                d = row["date_of_visit"]
                if a["time_min"] <= d <= a["time_max"]:
                    daily.setdefault(d, []).append(row)
            points = []
            for d, group in sorted(daily.items()):
                metric = a["value_to_plot"]
                if metric == "session_duration_seconds":
                    y = sum(int(r[metric]) for r in group) / len(group)
                elif metric == "total_visits":
                    y = len(group)
                elif metric == "user_engaged":
                    y = sum(r[metric] == "True" for r in group)
                else:
                    y = sum(r["traffic_source"] == metric.removeprefix("visits_") for r in group)
                points.append((d, y))
            assert points
            results.append((a["plot_type"], metric, points))
        else:
            field = "event_id" if "event_id" in a else "email_id"
            (target,) = [r for r in rows if r[field] == a[field]]
            if a["action"].startswith("delete"):
                rows.remove(target)
            elif a["action"] == "update_event":
                target[a["field"]] = a["new_value"]
            else:
                raise ValueError("unknown action")
    return rows, sorted(results)


def _moves(k, files, j):
    targets = {}
    for path, data in files.items():
        name = Path(path).name
        if k.endswith("/372"):
            s = data.decode()
            status = {"Pending Processing": "pending", "Pending Approval": "awaiting_approval", "In Progress": "in_progress"}[s.split("Status: ")[-1].strip()]
            dest = "temp_pending/" + status + "_" + re.search(r"TEMP-202602-\d\d", s)[0] + ".txt"
        else:
            (line,) = [s for s in j["rubrics"][1:7] if name in s]
            dest = re.search(r"[1-6]_\w+?(?=文件夹|\x60)", line)[0] + "/" + name
        targets[path] = dest
    return targets


def _check_moves(k, files, j, out, actual):
    targets = _moves(k, files, j)
    if {dest: files[src] for src, dest in targets.items()} != {n: b for n, b in actual.items() if n != out}:
        return False
    log = actual[out].decode("utf-8-sig")
    for src, dest in targets.items():
        a, b = (Path(src).name, Path(dest).name) if k.endswith("/372") else dest.split("/")
        lines = [s for s in log.splitlines() if a in s and b in s]
        if len(lines) != 1:
            return False
        if not k.endswith("/372") and len(lines[0].replace(a, "").replace(b, "").replace("|", "").strip()) < 3:
            return False
    if k.endswith("/372"):
        return bool(re.search(r"\d\d:\d\d", log) and re.search(r"total\D*25\D*success\D*25\D*fail\D*0\b", log, re.I))
    return "#" in log and "|" in log


def _anonymous(files, patterns, actual):
    import pymupdf as pdf
    for name, data in files.items():
        with pdf.open(stream=data) as start, pdf.open(stream=actual["redacted/" + name], filetype="pdf") as end:
            if (len(start) != len(end) or end.is_repaired or end.metadata.get("author")
                    or end.embfile_count() or end.get_xml_metadata()):
                return False
            for a, b in zip(start, end):
                if any(link.get("uri", "").lower().startswith("mailto:") for link in b.get_links()):
                    return False
                text = b.get_text()
                if a.rect != b.rect or any(b.search_for(x) for group in patterns[name].values() for x in group):
                    return False
                old, new = Counter(a.get_text().split()), Counter(text.split())
                if sum((old & new).values()) < 0.80 * sum(old.values()) or len(text) > len(a.get_text()) + 30:
                    return False
                x, y = [p.get_pixmap(matrix=pdf.Matrix(0.35, 0.35), colorspace=pdf.csGRAY).samples for p in (a, b)]
                if sum(abs(u - v) > 40 for u, v in zip(x, y)) > 0.1 * len(x):
                    return False
    return True


def _inventory(root):
    result = {}
    size = 0
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError("link")
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if rel.startswith((".agents/", ".gemini/", ".git/", "__pycache__/")):
                continue
            size += p.stat().st_size
            assert size <= 150_000_000
            result[rel] = p.read_bytes()
    return result


def test_office_delivery():
    k = REF["source_id"]
    out = REF["out"]
    if "files_b64" in REF:
        files = {n: base64.b64decode(v) for n, v in REF["files_b64"].items()}
        orig_ok = lambda act: all(act.get(n) == b for n, b in files.items())
        orig_keys = set(files)
    else:
        files = {}
        orig_sha = REF["files_sha256"]
        orig_ok = lambda act: all(n in act and hashlib.sha256(act[n]).hexdigest() == h for n, h in orig_sha.items())
        orig_keys = set(orig_sha)
    gold = base64.b64decode(REF["gold_b64"]) if "gold_b64" in REF else REF["gold"]
    actual = _inventory(APP)
    if k.startswith("WS:"):
        assert _check_moves(k, files, gold, out, actual)
        return
    assert orig_ok(actual), "original inputs modified"
    results = {n: b for n, b in actual.items() if n not in orig_keys}
    if k == "SB:paper-anonymizer":
        assert set(results) == {"redacted/" + n for n in files} and _anonymous(files, gold, results)
        return
    assert out in results and results[out], f"missing output {out}"
    b = results[out]
    if k == "SB:latex-formula-extraction":
        def tokens(data):
            return [re.sub(r"(?<!\\)\s+", "", line) for line in data.decode("utf-8-sig").splitlines() if line.strip()]
        assert tokens(b) == tokens(gold)
    elif out.endswith(".json"):
        x = json.loads(b, object_pairs_hook=_unique)
        if k.startswith("WB:"):
            assert sorted(x, key=_encode) == sorted(gold, key=_encode)
            assert _workbench(x, files) == _workbench(gold, files)
        else:
            assert x == gold
    elif k == "SB:jpg-ocr-stat":
        assert _receipt(b) == _receipt(gold)
    elif k == "SB:edit-pdf":
        assert _form(b) == _form(_form_oracle(files, gold))
    elif k.startswith("WE:"):
        assert _document(b) == _document(gold)
    else:
        raise AssertionError("unsupported task " + k)
