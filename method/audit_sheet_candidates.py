"""Offline SpreadsheetBench screening probes. Never used for production scores.

Inputs are the original CC BY-SA 4.0 archives from KAKA22/SpreadsheetBench,
revision ab0b742b0fc95b946f212d80ac7771b5531272e4. Value semantics follow
RUCKBReasoning/SpreadsheetBench evaluation/evaluation.py at 49b73a94775f.
The probes test cached target values, not formula execution or formatting.
"""

import argparse
import datetime as dt
import hashlib
import json
import re
import tarfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile

PACKAGES = {
    "9cf7228b54f1edcdd4b372eb736774adf29cb4f804c9920229bac6c154833399": ("full", 912),
    "10ef893dd29cb13ab97143ea787e68cdc9574a13873ab9a54e50b31dc03fc949": (
        "verified",
        400,
    ),
}


def pair_key(name):
    match = re.fullmatch(
        r"(?:(\d+)_.+_)?(input|answer|init|initial|golden) *\.xlsx", name
    )
    if not match:
        raise ValueError(f"unexpected workbook name {name!r}")
    side = "answer" if match[2] in ("answer", "golden") else "input"
    return match[1] or "1", side


def cases(path):
    """Read a fixed package in memory without extracting files to disk."""
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest not in PACKAGES:
        raise ValueError("unexpected SpreadsheetBench archive SHA256")
    version, expected = PACKAGES[digest]
    tasks, pairs = {}, defaultdict(dict)
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            if not member.isfile():
                continue
            p = PurePosixPath(member.name)
            if p.name == "dataset.json":
                for task in json.load(archive.extractfile(member)):
                    uid = str(task["id"])
                    if uid in tasks:
                        raise ValueError(f"duplicate task {uid}")
                    tasks[uid] = dict(task, version=version)
            elif p.suffix == ".xlsx":
                number, side = pair_key(p.name)
                pair = pairs[p.parent.name, number]
                if side in pair:
                    raise ValueError(f"duplicate workbook {p}")
                pair[side] = archive.extractfile(member).read()
    if len(tasks) != expected or set(tasks) != {uid for uid, _ in pairs}:
        raise ValueError("metadata and workbooks disagree")
    for uid, number in sorted(pairs):
        row = pairs[uid, number]
        if set(row) != {"input", "answer"}:
            raise ValueError(f"incomplete workbook pair {uid}/{number}")
        yield uid, number, tasks[uid], row["input"], row["answer"]


def normalize(value):
    if isinstance(value, dt.datetime):
        offset = value - dt.datetime(1899, 12, 30)
        return round(offset.days + offset.seconds / 86400, 0)
    if isinstance(value, dt.time):
        return str(value)[:-3]
    if value is None or value == "":
        return None
    if isinstance(value, (str, float, int)):
        try:
            return round(float(value), 2)
        except ValueError:
            pass
    return value


def cells(book, positions):
    from openpyxl.utils import range_boundaries

    total = 0
    for block in positions.split(","):
        name, sep, ref = block.partition("!")
        if not sep:
            name, ref = book.sheetnames[0], block
        name, ref = name.strip("'"), ref.strip("'")
        if name not in book.sheetnames:
            raise ValueError("reference sheet missing")
        if not re.fullmatch(r"[A-Z]+[1-9]\d*(?::[A-Z]+[1-9]\d*)?", ref):
            raise ValueError("invalid target range")
        left, top, right, bottom = range_boundaries(ref)
        total += (right - left + 1) * (bottom - top + 1)
        if right < left or bottom < top or right > 16384 or bottom > 1048576:
            raise ValueError("reversed or out-of-bounds target")
        if total > 500_000:
            raise ValueError("oversized target")
        for column in range(left, right + 1):
            for row in range(top, bottom + 1):
                yield name, row, column


def copyable_examples(before, expected):
    """Look for complete same-coordinate examples. Generic input sheets do not count."""
    examples = [
        (ws, ws.max_row, ws.max_column)
        for ws in before
        if re.search(
            r"result|example|sample|output|solut|answer|desired|expected|示例|答案|结果",
            ws.title,
            re.IGNORECASE,
        )
    ]
    matches = 0
    for name, region in expected.items():
        if sum(v is not None for _, _, v in region) < 2:
            continue
        for ws, height, width in examples:
            if ws.title == name:
                continue
            if all(
                v
                == (
                    normalize(ws.cell(r, c).value)
                    if r <= height and c <= width
                    else None
                )
                for r, c, v in region
            ):
                matches += 1
                break
    return matches


def probe(source, answer, positions):
    """Make four paired comparisons in memory, without saving/recalculating XLSX."""
    from openpyxl import load_workbook

    before, golden = (
        load_workbook(BytesIO(b), data_only=True) for b in (source, answer)
    )
    formulas = load_workbook(BytesIO(answer), data_only=False)
    reference = load_workbook(BytesIO(answer), data_only=True)
    missing = set()
    expected, actual, positive = [], [], []
    regions = defaultdict(list)
    n_formula = n_uncached = errors = 0
    for name, row, col in dict.fromkeys(cells(golden, positions)):
        target = golden[name].cell(row, col)
        if formulas[name].cell(row, col).data_type == "f":
            n_formula += 1
            n_uncached += target.value is None
        errors += target.data_type == "e"
        expected.append(normalize(target.value))
        positive.append(normalize(reference[name].cell(row, col).value))
        regions[name].append((row, col, expected[-1]))
        if name in before:
            actual.append(normalize(before[name].cell(row, col).value))
        else:
            missing.add(name)
            actual.append(object())
    if not expected:
        raise ValueError("empty target")
    corrupted = expected.copy()
    corrupted[0] = "SHUMASTER_WRONG" if expected[0] != "SHUMASTER_WRONG" else None
    return {
        "targets": len(expected),
        "changed": sum(a != b for a, b in zip(actual, expected)),
        "formulas": n_formula,
        "uncached": n_uncached,
        "errors": errors,
        "missing_sheets": len(missing),
        "example_sheets": copyable_examples(before, regions),
        "reference": expected == positive,
        "unchanged": expected == actual,
        "blank": expected == [None] * len(expected),
        "wrong_cell": expected == corrupted,
    }


def inspect_case(item):
    uid, number, task, source, answer = item
    row = {
        "id": uid,
        "version": task.get("version"),
        "case": number,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "answer_sha256": hashlib.sha256(answer).hexdigest(),
        "instruction_sha256": hashlib.sha256(
            task.get("instruction", "").encode()
        ).hexdigest(),
        "position": task["answer_position"],
    }
    try:
        row.update(probe(source, answer, row["position"]))
    except (ValueError, KeyError, BadZipFile) as exc:
        row["error"] = (
            str(exc)
            if type(exc) is ValueError
            and str(exc)
            in (
                "reference sheet missing",
                "invalid target range",
                "oversized target",
                "empty target",
                "reversed or out-of-bounds target",
            )
            else type(exc).__name__
        )
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    args = parser.parse_args()
    try:
        import openpyxl
    except ImportError:
        parser.error("openpyxl is required. Use the Python environment from env.txt.")
    print("openpyxl", openpyxl.__version__)
    rows, versions = [], set()
    with ProcessPoolExecutor(args.workers) as pool:
        for package in args.archives:
            batch = list(pool.map(inspect_case, cases(package), chunksize=4))
            version = batch[0]["version"]
            if version in versions:
                raise ValueError(f"repeated archive {version}")
            versions.add(version)
            rows.extend(batch)
            print(
                version,
                len(batch),
                "cases",
                sum("error" in r for r in batch),
                "check errors",
                flush=True,
            )
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(rows, output, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
