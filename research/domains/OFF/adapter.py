"""Public subprocess entry points. Requires the offline snapshot described in HANDOFF.md."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import *


def task(task_id):
    return next(x for x in load(HERE / "tasks.json") if x["id"] == task_id)


def digest(files):
    return hashlib.sha256(json.dumps({n: hashlib.sha256(b).hexdigest() for n, b in files.items()},
                                     sort_keys=True).encode()).hexdigest()


def get(t):
    q, files, out, g = bundle(t["source_id"])
    if digest(files) != t["inputs_sha256"] or digest({"prompt": q.encode(), "reference": encode(g)}) != t["oracle_sha256"]:
        raise RuntimeError("OFF snapshot changed")
    return q, files, out, g


def encode(g):
    return g if isinstance(g, bytes) else json.dumps(g, ensure_ascii=False, sort_keys=True).encode()


def put(root, files):
    for n, data in files.items():
        p = root / n
        if not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("unsafe path")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def prepare(task_id, workdir):
    q, files, out, g = get(task(task_id))
    root = Path(workdir)
    root.mkdir(exist_ok=True, parents=True)
    if any(root.iterdir()):
        raise ValueError("requires empty workdir")
    put(root, files)
    return q + "\nFinal delivery: " + out + ". Keep original inputs unless asked to move them. Do not leave other files."


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("duplicate key")
    return d


def matches(k, files, out, gold, actual, expected):
    if k.startswith("WS:"):
        return check_moves(k, files, gold, out, actual)
    if any(actual.get(n) != b for n, b in files.items()):
        return False
    results = {n: b for n, b in actual.items() if n not in files}
    if k == "SB:paper-anonymizer":
        return set(results) == {"redacted/" + n for n in files} and anonymous(files, gold, results)
    if list(results) != [out] or not results[out]:
        return False
    b = results[out]
    if k.startswith("WT:"):
        return spreadsheet(b, expected, book(files["input.xlsx"]), k)
    if k.startswith("DocVQA:"):
        return b.decode("utf-8-sig").strip() in gold
    if k == "SB:latex-formula-extraction":
        def tokens(data):
            return [re.sub(r"(?<!\\)\s+", "", line) for line in data.decode("utf-8-sig").splitlines() if line.strip()]
        return tokens(b) == tokens(gold)
    if out.endswith(".json"):
        x = json.loads(b, object_pairs_hook=unique)
        if k.startswith("WB:"):
            return sorted(x, key=encode) == sorted(gold, key=encode) and workbench(x, files) == expected
        if k.startswith("KRA:"):
            x["sources"] = sorted(x["sources"])
            if isinstance(gold["answer"], list) and "easy" in k:
                x["answer"] = sorted(x["answer"])
        return x == gold
    return parser(k)(b) == expected


def parser(k):
    return {"SB:jpg-ocr-stat": receipt, "SB:edit-pdf": form}.get(
        k, {"WE": document, "WT": book, "PP": slides}.get(k.split(":")[0]))


def inventory(root):
    result = {}
    size = 0
    if root.is_symlink() or root.is_junction():
        raise ValueError("link")
    for p in root.rglob("*"):
        if p.is_symlink() or p.is_junction():
            raise ValueError("link")
        if p.is_file():
            size += p.stat().st_size
            if size > 150_000_000 or p.stat().st_nlink > 1:
                raise ValueError("size/link")
            result[p.relative_to(root).as_posix()] = p.read_bytes()
    return result


def grade(task_id, workdir):
    t = task(task_id)
    if t["status"] == "review":
        raise RuntimeError("requires separate human evaluation")
    _, files, out, g = get(t)
    k = t["source_id"]
    expected = None
    if parser(k):
        expected = parser(k)(form_oracle(files, g) if k == "SB:edit-pdf" else g)
    if k.startswith("WB:"):
        expected = workbench(g, files)
    try:
        ok = matches(k, files, out, g, inventory(Path(workdir)), expected)
    except (OSError, ImportError, MemoryError):
        raise
    except Exception as e:
        return dict(score=0, detail=f"交付不可解析或格式错误 ({type(e).__name__})")
    return dict(score=100 if ok else 0, detail=("通过 " if ok else "未通过 ") + t["check"])


def reference(k, files, out, gold):
    if k.startswith("WS:"):
        targets = moves(k, files, gold)
        result = {dest: files[src] for src, dest in targets.items()}
        if k.endswith("/372"):
            lines = ["Start 09:00"] + [Path(src).name + " -> " + dest for src, dest in targets.items()]
            lines.append("Total 25 Success 25 Failed 0")
        else:
            lines = ["# Classification", "|Folder|File|Description|", "|---|---|---|"]
            for n, data in result.items():
                lines.append("|" + n.replace("/", "|") + "|" + data.decode("utf-8-sig").splitlines()[0] + "|")
        result[out] = "\n".join(lines).encode()
        return result
    if k == "SB:paper-anonymizer":
        return dict(redact(files, gold))
    if k == "SB:edit-pdf":
        return {out: form_oracle(files, gold)}
    if k.startswith("DocVQA:"):
        return {out: gold[0].encode()}
    return {out: encode(gold)}


def corrupt(k, root, out, files):
    p = root / out
    if k.startswith("WS:"):
        next(x for x in root.rglob("*") if x.is_file() and x != p).write_bytes(b"changed")
    elif k == "SB:paper-anonymizer":
        (p / "paper1.pdf").write_bytes(files["paper1.pdf"])
    elif k.startswith("WE:"):
        d = docx.Document(p)
        d.add_paragraph("unexpected")
        d.save(p)
    elif k.startswith("PP:"):
        d = pptx.Presentation(p)
        d.slides[-1].shapes.title.text = "wrong"
        d.save(p)
    elif out.endswith(".xlsx"):
        d = openpyxl.load_workbook(p)
        d.active["A1"] = "changed"
        d.save(p)
    elif out.endswith(".pdf"):
        with pdf.open(p) as d:
            d[0].insert_text((30, 30), "wrong")
            b = d.tobytes()
        p.write_bytes(b)
    elif out.endswith(".json"):
        x = load(p)
        if isinstance(x, list):
            x.append(x[0])
        else:
            x[next(iter(x))] = None
        p.write_bytes(encode(x))
    else:
        p.write_bytes(p.read_bytes() + b"wrong")


def selftest(task_id):
    t = task(task_id)
    k = t["source_id"]
    if t["status"] == "review":
        from blind import test_review
        return test_review(task_id)
    _, files, out, g = get(t)
    results = {}
    with tempfile.TemporaryDirectory(dir=LOCAL) as td:
        root = Path(td)
        def verify(label, want=0):
            r = grade(task_id, root)
            results[label] = r["score"]
            if r["score"] != want:
                raise AssertionError((task_id, label, r))
        verify("missing")
        prepare(task_id, root)
        verify("unchanged")
        if not k.startswith("WS:") and out != "redacted":
            put(root, {out: b""})
            verify("empty")
            put(root, {out: next(iter(files.values()))})
            verify("copy")
        answer = reference(k, files, out, g)
        if k.startswith("WS:"):
            for n in files:
                (root / n).unlink()
        put(root, answer)
        verify("reference", 100)
        corrupt(k, root, out, files)
        verify("wrong")
        if k.startswith("WT:"):
            w = openpyxl.load_workbook(io.BytesIO(g))
            if k.endswith("2574"):
                w.active.conditional_formatting._cf_rules.clear()
            else:
                next(c for c in w.active._cells.values() if c.data_type == "f").value = "=0"
            w.save(root / out)
            verify("wrong_target")
    return results
