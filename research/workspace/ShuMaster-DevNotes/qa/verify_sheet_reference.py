"""Independent comparison with audited upstream cell_level_compare, no shelling out to a solver."""
from pathlib import Path
from contextlib import redirect_stdout
from io import BytesIO
import ast, datetime, hashlib, json, os, sys, warnings
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import openpyxl
from openpyxl.cell import MergedCell

BASE = Path(__file__).resolve().parents[2]
DATA = BASE / "题库说明/选题实证"
SNAPSHOT = DATA / "上游快照"
sys.path.insert(0, str(BASE / "ShuMaster-Candidates"))
from method.audit_sheet_candidates import cases

@lru_cache(None)
def original():
    source = (SNAPSHOT / "evaluation.py").read_bytes()
    if hashlib.sha256(source).hexdigest() != "4ae77cee8df01d1f34684fceab972810d696886533d33be2e89373de6b4d3de3":
        raise ValueError("unrecognized grader")
    tree = ast.parse(source)
    allowed = {"datetime_to_float", "transform_value", "compare_cell_value",
               "col_num2name", "col_name2num", "parse_cell_range",
               "generate_cell_names","cell_level_compare","compare_workbooks"}
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in allowed]
    assert {n.name for n in tree.body} == allowed
    functions = dict(datetime=datetime, os=os, openpyxl=openpyxl)
    exec(compile(tree, "SpreadsheetBench/evaluation.py", "exec"), functions)
    return functions

def check(item):
    uid, num, row, inp, gold = item
    result = dict(id=uid,version=row["version"],case=num)
    try:
        with warnings.catch_warnings(), open(os.devnull,"w") as null, redirect_stdout(null):
            warnings.simplefilter("ignore",UserWarning)
            upstream = original()
            target, submission, unchanged = [
                openpyxl.load_workbook(BytesIO(b),data_only=True)
                for b in (gold,gold,inp)]
            ranges = []
            for token in row["answer_position"].split(","):
                name, area = token.split("!") if "!" in token else (target.sheetnames[0],token)
                ranges.append((name.strip("'"),area.strip("'")))
            def score(book):
                return all([upstream["cell_level_compare"](target,book,n,a)[0] for n,a in ranges])
            result["reference"] = score(submission)
            result["unchanged"] = score(unchanged)
            blank = openpyxl.Workbook()
            blank.remove(blank.active)
            for n in target.sheetnames:
                blank.create_sheet(n)
            result["blank"] = score(blank)
            edited = False
            for n,a in ranges:
                for ref in upstream["generate_cell_names"](a):
                    cell = submission[n][ref]
                    if not isinstance(cell, MergedCell):
                        cell.value = "!SHUMASTER_NEGATIVE!" if cell.value != "!SHUMASTER_NEGATIVE!" else None
                        edited = True
                        break
                if edited:
                    break
            result["wrong_cell"] = score(submission) if edited else None
    except Exception as e:
        result["error"] = type(e).__name__
    return result

if __name__ == "__main__":
    rows=[]
    with ProcessPoolExecutor(3) as pool:
        for path in sorted(SNAPSHOT.glob("*.tar.gz")):
            batch=list(pool.map(check,cases(path),chunksize=3))
            print(path.name,len(batch),"errors",sum('error'in x for x in batch),flush=True)
            rows.extend(batch)
    out=DATA/"独立判分复核.json"
    out.write_text(json.dumps(rows,ensure_ascii=False,indent=1),"utf8")
    def key(r):return r["version"],r["id"],r["case"]
    checkmap={key(r):r for r in json.loads((DATA/"工作簿探测.json").read_text("utf8"))}
    assert len(rows)==len(checkmap)==3129 and {key(r) for r in rows}==set(checkmap)
    comparable=0
    for upstream in rows:
        local=checkmap[key(upstream)]
        if "error" in local: continue
        for field in ("reference","unchanged","blank","wrong_cell"):
            assert field in upstream and local[field]==upstream[field], (key(local),field,upstream)
        comparable+=1
    print(comparable,"cases fully agree on all 4 checks")
