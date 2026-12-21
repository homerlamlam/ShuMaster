"""Checks operate on bytes only. Never open external relationships or execute a submission."""
from sources import *
from lxml import etree as ET
from collections import Counter
import datetime
import tempfile
import subprocess


def xml(node):
    # Ignore namespace prefixes and Word's session identifiers.
    name = ET.QName(node).localname
    attrs = sorted((k, v) for k, v in node.attrib.items() if not ET.QName(k).localname.startswith("rsid"))
    return (node.tag, attrs, node.text or "", [xml(x) for x in node if isinstance(x.tag, str) and ET.QName(x).localname not in ("proofErr", "lastRenderedPageBreak")])


def package(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if len(set(names)) != len(names) or sum(i.file_size for i in z.infolist()) > 100_000_000:
            raise ValueError("package size or duplicate member")
        parts = {}
        for n in names:
            if n.endswith("/"):
                continue
            b = z.read(n)
            if n.endswith((".xml", ".rels")):
                node = ET.fromstring(b, parser=ET.XMLParser(resolve_entities=False, no_network=True))
                if n.startswith("word/") and n.endswith(".xml"):
                    parts[n] = xml(node)
                elif n.endswith(".rels"):
                    parts[n] = sorted((x.get("Type"), x.get("TargetMode", ""), x.get("Target")) for x in node)
                elif n.startswith("customXml/"):
                    parts[n] = xml(node)
            else:
                parts[n] = hashlib.sha256(b).digest()
        return parts


def document(b):
    docx.Document(io.BytesIO(b))
    return package(b)


def slides(b):
    parts = package(b)
    deck = pptx.Presentation(io.BytesIO(b))
    result = []
    for s in deck.slides:
        shapes = []
        for obj in s.shapes:
            if obj.left < 0 or obj.top < 0 or obj.left + obj.width > deck.slide_width or obj.top + obj.height > deck.slide_height:
                raise ValueError("object outside slide")
            if obj.has_table:
                if obj.left < s.shapes[1].left + s.shapes[1].width:
                    raise ValueError("table overlaps body")
                shapes.append(("table", [[c.text for c in row.cells] for row in obj.table.rows], obj.left >= deck.slide_width * .45))
            elif obj.has_text_frame:
                text = []
                for p in obj.text_frame.paragraphs:
                    runs = [(r.text.rstrip(), r.font.size, r.font.bold, r.font.italic, r.font.underline,
                             str(r.font.color.rgb) if r.font.color.type == 1 else None) for r in p.runs]
                    text.append((p.alignment, runs))
                shapes.append((obj.placeholder_format.idx if obj.is_placeholder else None, text))
            else:
                raise ValueError("extra object")
        bg = s.background.fill
        result.append((str(bg.fore_color.rgb) if bg.type == 1 else None, shapes,
                       bool(s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())))
    return deck.slide_width, deck.slide_height, result, parts


def book(b):
    parts = package(b)
    wb = openpyxl.load_workbook(io.BytesIO(b))
    values = []
    for sheet in wb:
        cells = {}
        for c in sheet._cells.values():
            if c.value is None and not c.has_style and not c.comment:
                continue
            v = c.value
            if c.data_type == "f":
                v = re.sub(r"\s+", "", v.upper())
                v = re.sub(r"^=SUM\(([A-Z]\d+[-*][A-Z]\d+)\)$", r"=\1", v)
            cells[c.coordinate] = (v, c.data_type, c.number_format, str(c.font), str(c.fill),
                                   str(c.alignment), str(c.border), str(c.protection), str(c.comment))
        rules = [(str(a.sqref), xml(rule.to_tree()), str(rule.dxf)) for a in sheet.conditional_formatting for rule in a.rules]
        values.append((sheet.title, sheet.sheet_state, cells, str(sheet.merged_cells), rules,
                       sheet.auto_filter.ref, list(sheet.tables), len(sheet._charts), len(sheet._images),
                       [(i, x.hidden) for i, x in sheet.row_dimensions.items() if x.hidden],
                       [(i, x.hidden) for i, x in sheet.column_dimensions.items() if x.hidden]))
    return values, {k: v for k, v in parts.items() if not k.startswith("xl/printerSettings/") and
                    (not k.endswith(".rels") or any(t[1] == "External" for t in v))}


def spreadsheet(candidate, expected, original, key):
    got = book(candidate)
    if key.endswith(("700", "1292")):
        import math
        s = openpyxl.load_workbook(io.BytesIO(candidate), data_only=True).active
        if key.endswith("700"):
            pvr = s["C8"].value * s["D8"].value
            left = s["C8"].value - pvr
            totals = {"E8": pvr, "F8": left, "H8": left - s["G8"].value}
        else:
            totals = {f"{col}12": sum(s[f"{col}{row}"].value or 0 for row in range(2, 12))
                      for col in "BCD"}
            totals["B13"] = totals["B12"] - 25020 - 452900
        for address, value in totals.items():
            cached = s[address].value
            if cached is not None and not math.isclose(cached, value, rel_tol=1e-12):
                return False
    for ((_, _, cells, *_), (_, _, target, *_), (_, _, initial, *_)) in zip(got[0], expected[0], original[0], strict=True):
        for address, ref in target.items():
            if ref != initial.get(address) and address in cells:
                # Do not require unrequested decoration of new cells.
                if cells[address][:2] == ref[:2] and cells[address][2] in ("General", ref[2]):
                    cells[address] = ref
    return got == expected


def receipt(b):
    package(b)
    w = openpyxl.load_workbook(io.BytesIO(b))
    s = w.active
    if w.sheetnames != ["results"] or s.max_column != 3 or s.max_row > 100 or s.sheet_state != "visible":
        raise ValueError("receipt dimensions")
    return list(s.values)


def workbench(actions, files):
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
            if not points:
                raise ValueError("no plot data")
            results.append((a["plot_type"], metric, points))
        else:
            field = "event_id" if "event_id" in a else "email_id"
            target, = [r for r in rows if r[field] == a[field]]
            if a["action"].startswith("delete"):
                rows.remove(target)
            elif a["action"] == "update_event":
                target[a["field"]] = a["new_value"]
            else:
                raise ValueError("unknown action")
    return rows, sorted(results)


def moves(k, files, j):
    targets = {}
    for path, data in files.items():
        name = Path(path).name
        if k.endswith("/372"):
            s = data.decode()
            status = {"Pending Processing": "pending", "Pending Approval": "awaiting_approval", "In Progress": "in_progress"}[s.split("Status: ")[-1].strip()]
            dest = "temp_pending/" + status + "_" + re.search(r"TEMP-202602-\d\d", s)[0] + ".txt"
        else:
            line, = [s for s in j["rubrics"][1:7] if name in s]
            dest = re.search(r"[1-6]_\w+?(?=文件夹|\x60)", line)[0] + "/" + name
        targets[path] = dest
    return targets


def check_moves(k, files, j, out, actual):
    targets = moves(k, files, j)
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


def redact(files, patterns):
    for name, data in files.items():
        with pdf.open(stream=data) as d:
            for page in d:
                for words in patterns[name].values():
                    for phrase in words:
                        for rect in page.search_for(phrase):
                            page.add_redact_annot(rect, fill=(0, 0, 0))
                page.apply_redactions()
            d.set_metadata({})
            d.del_xml_metadata()
            yield "redacted/" + name, d.tobytes(garbage=4, deflate=True)


def anonymous(files, patterns, actual):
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
                if sum((old & new).values()) < .80 * sum(old.values()) or len(text) > len(a.get_text()) + 30:
                    return False
                x, y = [p.get_pixmap(matrix=pdf.Matrix(.35, .35), colorspace=pdf.csGRAY).samples for p in (a, b)]
                if sum(abs(u-v) > 40 for u, v in zip(x, y)) > .1 * len(x):
                    return False
    return True


def form_oracle(files, script):
    # Execute only the pinned upstream reference, never any file from the submission.
    if hashlib.sha256(script.encode()).hexdigest() != "94b9561149b14e184060bfa52783fb88460a570aa8caaa70c051d7b784786749":
        raise ValueError("unknown oracle")
    code = script.split("<<'PY'\n")[1].split("\nPY\n")[0]
    with tempfile.TemporaryDirectory(dir=LOCAL) as td:
        paths = [Path(td) / n for n in ("input.pdf", "input.txt", "out.pdf")]
        for p, data in zip(paths, files.values()):
            p.write_bytes(data)
        setup = f"import sys; sys.path.append({str(R/'deps4')!r})\n"
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", setup + code, *paths],
                       check=True, capture_output=True, cwd=td, timeout=30)
        return paths[-1].read_bytes()


def form(b):
    with pdf.open(stream=b, filetype="pdf") as d:
        if len(d) != 1 or d.is_repaired or d.embfile_count():
            raise ValueError("form structure")
        p = d[0]
        return p.rect, sorted((w[4], round(w[0]), round(w[1])) for w in p.get_text("words")), p.get_pixmap().digest
