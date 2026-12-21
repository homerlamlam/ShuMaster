"""FIN offline adapters. Never run submitted programs or workbook formulas."""
import csv
import json
import os
import re
import shutil
import sys
import tempfile
from decimal import Decimal as D, InvalidOperation
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FIN_ROOT", HERE.parents[3]))
QA = ROOT / "题库说明/逐题验收"
DATA = ROOT / "领域开发/FIN"
RAW = QA / "raw"
sys.path.append(str(QA / "pkg"))
CAT = ROOT / "题库说明/专项题库初版/分领域/金融与经济"


def read(p):
    return p.read_text(encoding="utf-8-sig")


@lru_cache(None)
def candidates(n):
    return list(csv.DictReader(read(next(CAT.glob(f"FIN-0{n}*.csv"))).splitlines(True)))


@lru_cache(None)
def ar():
    out = {}
    for line in read(RAW / "7f851889ca31bc6301e345c6.bin").splitlines():
        a = json.loads(line)
        for q in a["instances"]:
            out[q["task_id"]] = a["table"], q
    return out


@lru_cache(None)
def tat():
    out = {}
    for source in {r["来源"] for r in candidates(1) if r["题号"].startswith("TAT:")}:
        r = next(r for r in candidates(1) if r["来源"] == source)
        for a in json.loads(read(RAW / Path(r["原件"]).name)):
            for q in a["questions"]:
                out[q["uid"][:8]] = (source, a, q)
    return out


def number(s):
    if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", s):
        raise ValueError("金额格式")
    return D(s.replace(",", ""))


def cells(s):
    return [x.strip() for x in s.strip().strip("|").split("|")]


def parse_table(s):
    lines = [cells(x) for x in s.splitlines() if x.strip()]
    if lines[0] != ["项目", "2022", "2023"] or len(lines[1]) != 3 or not all(
            re.fullmatch(":?-{3,}:?", x) for x in lines[1]):
        raise ValueError("表头")
    out = {}
    for name, a, b in lines[2:]:
        if name in out:
            raise ValueError("重复项")
        out[name] = number(a), number(b)
    return out


def audited(uid):
    table, q = ar()[uid]
    gold = parse_table(q["ground_truth"])
    rows = {}
    for line in table.splitlines():
        if line.startswith("#"):
            section = line.strip("# ")
            header = None
        elif "|" in line:
            parts = cells(line)
            if header is None:
                header = [x[:4] for x in parts]
            elif parts[0] in gold:
                k = parts[0]
                if k in rows or tuple(number(parts[header.index(y)]) for y in ("2022", "2023")) != gold[k]:
                    raise ValueError(k)
                rows[k] = section
    if rows.keys() != gold.keys() or not any(a != b for a, b in gold.values()):
        raise ValueError(uid)
    return rows


def invoice(uid):
    q = json.loads(read(DATA / (uid + ".json")))
    keys = ("subtotal", "vat_rate", "vat_amount", "discount_amount", "total")
    a = {k: D(q[k]) for k in keys}
    items = [{k: D(str(r[k])) for k in ("quantity", "unit_price", "amount")} for r in q["line_items"]]
    if (any(r["quantity"] * r["unit_price"] != r["amount"] for r in items)
            or sum(r["amount"] for r in items) != a["subtotal"]
            or abs(a["subtotal"] * a["vat_rate"] - a["vat_amount"]) > D(".005")
            or a["subtotal"] + a["vat_amount"] - a["discount_amount"] != a["total"]):
        raise RuntimeError(uid)
    return dict(a, line_items=items, is_consistent=not q["error_note"], is_credit_note=q["is_credit_note"])


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("重复键")
    return dict(pairs)


def ref(t):
    if t["kind"]=="macro":
        return "ABCD"[macro(t)["answer"]]
    if t["kind"] == "ar":
        return ar()[t["source_id"]][1]["ground_truth"]
    if t["kind"] == "inv":
        a = invoice(t["source_id"])
        q = json.loads(read(DATA / (t["source_id"] + ".json")))
        for item, r in zip(a["line_items"], q["line_items"]):
            item["description"] = r["description"]
        a.update(assumptions=[], discount_description=(q["discount"] or {}).get("description"),
                 inconsistencies=[q["error_note"]] if q["error_note"] else [])
        return json.dumps(a, default=float)
    q = tat()[t["source_id"][:8]][2]
    vals = q["answer"]
    if not isinstance(vals,list):
        vals = [vals]
    return json.dumps(dict(values=[float(re.sub(r"[^0-9.-]","",str(x))) for x in vals],
                           unit=t["unit"], evidence=t["evidence"]))


def macro(t):
    import pyarrow.parquet as pq
    return pq.read_table(DATA/"macro.parquet").to_pylist()[t["index"]]


def check(t, s):
    if t["kind"]=="macro":
        return s.strip().upper()==ref(t)
    if t["kind"] == "ar":
        return parse_table(s) == parse_table(ref(t))
    a = json.loads(s, object_pairs_hook=unique, parse_int=D, parse_float=D)
    if t["kind"] == "inv":
        g = invoice(t["source_id"])
        if not isinstance(a["inconsistencies"], list) or bool(a["inconsistencies"]) == g["is_consistent"]:
            return False
        for item in a["line_items"]:
            if not item.pop("description", "").strip():
                return False
        return (all(a[k] is g[k] for k in ("is_consistent", "is_credit_note"))
                and all(type(a[k]) is D for k in ("subtotal","vat_rate","vat_amount","discount_amount","total"))
                and all(type(x) is D for r in a["line_items"] for x in r.values())
                and all(a[k] == v for k,v in g.items()))
    return (all(type(x) is D for x in a["values"])
            and a == json.loads(ref(t), parse_float=D, parse_int=D))


@lru_cache(None)
def tasks():
    return {t["id"]: t for t in json.loads(read(HERE / "tasks.json"))}


def prepare(task_id, workdir):
    t = tasks()[task_id]
    k, uid = t["kind"], t["source_id"]
    if k=="macro":
        q = macro(t)
        return q["question"]+"\n"+"\n".join(f"{c}. {x}" for c,x in zip("ABCD",q["choices"]))+"\n只交 answer.txt，填写唯一选项字母。"
    if k == "ss":
        return ss_prepare(uid,workdir)
    if k == "rec":
        return rec_prepare(t, workdir)
    if k == "ar":
        table, q = ar()[uid]
        (workdir / "report.md").write_text(table, encoding="utf8")
        return q["company"] + " " + q["task"] + "\n用 report.md 原表金额，不换单位。只交 answer.md，保留原项目名，每项一行。"
    if k == "inv":
        return read(DATA / "condition_b_engineered.txt").replace("{invoice_text}", read(DATA / (uid+".md"))) + (
            "\nSave as answer.json. Use the corrected total before conditional discounts. Keep invoice line order.")
    if k == "gdp":
        return gdp_prepare(workdir)
    _, a, q = tat()[uid[:8]]
    (workdir / "report.json").write_text(json.dumps(dict(table=a["table"]["table"],
        paragraphs=[p["text"] for p in a["paragraphs"]]), ensure_ascii=False), encoding="utf8")
    return q["question"] + "\n依据 report.json，交 answer.json，仅含 values（按题目顺序的数字数组，最多两位小数）、unit（USD、USD million、USD thousand、thousand shares、GBP million、percent 或 ratio）、evidence（直接支持数值的行号数组，表从 T0 起，段落从 P0 起，按升序去重，排除表头）。百分数用百分数值。" + t["note"]


def grade(task_id, workdir):
    t = tasks()[task_id]
    if t["kind"] == "ss":
        return ss_grade(t["source_id"],workdir)
    if t["kind"] == "rec":
        return rec_grade(t, workdir)
    if t["kind"] == "gdp":
        return gdp_grade(workdir)
    p = workdir / {"ar":"answer.md","macro":"answer.txt"}.get(t["kind"],"answer.json")
    ref(t)
    ok = False
    if p.is_file() and not p.is_symlink() and p.stat().st_size <= 100000:
        try:
            ok = check(t, read(p))
        except (KeyError, ValueError, InvalidOperation, TypeError, IndexError, AttributeError, RecursionError):
            pass
    return dict(score=100 if ok else 0, detail="核对通过" if ok else "缺交或字段、数值、单位、依据不符")


def selftest(task_id):
    t = tasks()[task_id]
    with tempfile.TemporaryDirectory(dir=DATA) as d:
        w = Path(d)
        prepare(task_id,w)
        def test(expected):
            result = grade(task_id,w)
            if result["score"] != expected:
                raise AssertionError((task_id, expected, result))
        test(0)
        if t["kind"]=="macro":
            ans = ref(t)
            for value in list("ABCD")+[ans*2]:
                (w/"answer.txt").write_text(value,encoding="utf8")
                test(100 if value==ans else 0)
            return dict(passed=6)
        if t["kind"] == "ss":
            return ss_test(t["source_id"],w,test)
        if t["kind"] == "rec":
            return rec_test(t,w,test)
        if t["kind"] == "gdp":
            return gdp_test(w,test)
        ar_mode = t["kind"] == "ar"
        p = w / ("answer.md" if ar_mode else "answer.json")
        s = ref(t)
        p.write_text(s, encoding="utf8")
        test(100)
        if ar_mode:
            audited(t["source_id"])
            lines = s.strip().splitlines()
            def change(f):
                return "\n".join(lines[:2]+["| "+" | ".join(f(*cells(x)))+" |" for x in lines[2:]])
            bad = [change(lambda n,a,b:[n,b,a]), change(lambda n,a,b:[n,str(number(a)+1),b]),
                   change(lambda n,a,b:[n,str(number(a)*1000),str(number(b)*1000)]),
                   "\n".join(lines[:-1]), s.strip()+"\n"+lines[-1]]
        else:
            a = json.loads(s)
            if t["kind"] == "inv":
                v = a["line_items"]
                bad = [dict(a,total=a["total"]+1),dict(a,total=a["total"]*1000),
                       dict(a,line_items=v[:-1]),dict(a,line_items=v+v[:1]),dict(a,is_consistent=not a["is_consistent"])]
            else:
                v = a["values"]
                bad = [dict(a,unit="wrong"),dict(a,values=v[:-1]),dict(a,values=v+v[:1]),
                       dict(a,values=[v[0]+1]+v[1:]),dict(a,evidence=[])]
                if len(v)>1:
                    bad.append(dict(a,values=v[::-1]))
            bad = list(map(json.dumps,bad))
        for s in bad:
            p.write_text(s, encoding="utf8")
            test(0)
        return dict(passed=len(bad)+2)

# SpreadsheetBench v2 Verified: frozen upstream inputs, no Excel execution.
import ast
import io
import math
import operator
import zipfile

SHEETS = {
    "01_03": ["Working Capital Schedule","Fixed Assets Schedule","Debt Schedule","P&L - Segment 1"],
    "16_05": ["Valuation Summary and Football","Balance Sheet","BS_Sch"],
    "18_05": ["Milestones","Cash Budget","Cash Flow","Revenue","Ratio Analysis"],
}


@lru_cache(3)
def package(uid):
    base = "spreadsheetbench-v2-verified/Financial_Model/"
    with zipfile.ZipFile(DATA/"verified.zip") as z:
        row = next(x for x in json.loads(z.read(base+"dataset.json")) if x["id"]==uid)
        return row["instruction"],z.read(base+row["spreadsheet_path"]),z.read(base+row["golden_response_path"])


def ss_prepare(uid,w):
    prompt,inp,_ = package(uid)
    (w/"model.xlsx").write_bytes(inp)
    return prompt + """
离线版。原名 model.xlsx 交回，恢复以下表中的缺失公式，保持原表和其他数据：
""" + "、".join(SHEETS[uid]) + """
仅支持直接 A1 引用（可跨表）、数字、括号、加减乘除、SUM 和 AVERAGE，函数用逗号逐个列出单元格，不用范围。
使用原数据，不填常量。评分以原参考工作簿的冻结前置值逐格复算，数值容差相对 1e-7 或绝对 1e-7。
所有缺失格都需恢复，格式不单独给分。"""


def sheet_values(book,names):
    from openpyxl.utils import get_column_letter
    return {(name,get_column_letter(j)+str(i)):v for name in names
            for i,row in enumerate(book[name].values,1) for j,v in enumerate(row,1)
            if v is not None}


@lru_cache(3)
def ss_key(uid):
    import openpyxl
    _,inp,gold = package(uid)
    def load(data,cache=False):
        return openpyxl.load_workbook(io.BytesIO(data),read_only=True,data_only=cache,keep_links=False)
    original = load(inp)
    base = sheet_values(original,SHEETS[uid])
    answer = sheet_values(load(gold),SHEETS[uid])
    missing = {k:v for k,v in answer.items() if k not in base}
    dep = set(SHEETS[uid])
    for (name,cell),v in missing.items():
        dep.update(m[0] or m[1] for m in re.findall(r"(?:'([^']+)'|([A-Za-z_0-9]+))!",v))
    values = sheet_values(load(gold,True),dep)
    if uid=="18_05":
        values.setdefault(("Cash Budget","T41"),0)
    if len(missing)!={"01_03":45,"16_05":47,"18_05":41}[uid]:
        raise RuntimeError((uid,len(missing)))
    for k,v in missing.items():
        if not math.isclose(compute(v,k,values),values[k],rel_tol=1e-7,abs_tol=1e-7):
            raise RuntimeError((uid,k,v,values[k],compute(v,k,values)))
    return original.sheetnames,base,missing,values


def compute(formula,key,values):
    """Interpret only scalar arithmetic. No eval, callable lookup or external references."""
    from openpyxl.formula import Tokenizer
    if not isinstance(formula,str) or not formula.startswith("=") or len(formula)>512:
        raise ValueError(key)
    parts = []
    seen = False
    for tok in Tokenizer(formula).items:
        v = tok.value
        if tok.subtype=="RANGE":
            name,_,cell = v.replace("$","").rpartition("!")
            target = (name.strip("'") or key[0],cell.upper())
            if target==key or target not in values:
                raise ValueError(target)
            val = values[target]
            if type(val) not in (float,int):
                raise ValueError(target)
            parts.append("("+repr(val)+")")
            seen = True
        elif tok.subtype=="NUMBER":
            parts.append(repr(float(v)))
        elif v.upper() in ("SUM(","AVERAGE(","(",")",",","+","-","*","/"):
            parts.append(v.upper())
        elif tok.type!="WHITE-SPACE":
            raise ValueError(v)
    if not seen:
        raise ValueError("missing reference")
    def calc(node):
        if isinstance(node,ast.Constant) and type(node.value) in (float,int):
            return node.value
        if isinstance(node,ast.UnaryOp):
            return {ast.UAdd:operator.pos,ast.USub:operator.neg}[type(node.op)](calc(node.operand))
        if isinstance(node,ast.BinOp):
            op = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
            return op[type(node.op)](calc(node.left),calc(node.right))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.args and not node.keywords:
            return sum(map(calc,node.args))/{"SUM":1,"AVERAGE":len(node.args)}[node.func.id]
        raise ValueError("unsupported")
    return calc(ast.parse("".join(parts),mode="eval").body)


def ss_grade(uid,w):
    import openpyxl
    from openpyxl.formula.tokenizer import TokenizerError
    from xml.etree.ElementTree import ParseError
    names,base,missing,values = ss_key(uid)
    bad = dict(score=0,detail="缺交、原数据变更或工作簿格式错误")
    p = w/"model.xlsx"
    if not p.is_file() or p.is_symlink() or p.stat().st_size>5000000:
        return bad
    try:
        with zipfile.ZipFile(p) as z:
            if sum(x.file_size for x in z.infolist())>25000000 or any(
                    x.lower().endswith(".bin") or "externallinks" in x.lower() for x in z.namelist()):
                return bad
        book = openpyxl.load_workbook(io.BytesIO(p.read_bytes()),read_only=True,keep_links=False)
        if book.sheetnames!=names:
            return bad
        submitted = sheet_values(book,SHEETS[uid])
        if any(submitted.get(k)!=v for k,v in base.items()):
            return bad
        for k in missing:
            if not math.isclose(compute(submitted[k],k,values),values[k],rel_tol=1e-7,abs_tol=1e-7):
                return dict(score=0,detail=str(k)+" 复算不符")
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError,TokenizerError,ParseError,
            SyntaxError,zipfile.BadZipFile,RecursionError,AttributeError):
        return bad
    return dict(score=100,detail=f"{len(missing)} 个缺失公式复算通过")


def ss_test(uid,w,test):
    import openpyxl
    _,inp,gold = package(uid)
    p = w/"model.xlsx"
    p.write_bytes(b"")
    test(0)
    p.write_bytes(gold)
    test(100)
    _,_,missing,values = ss_key(uid)
    book = openpyxl.load_workbook(io.BytesIO(inp))
    for (name,c),v in missing.items():
        book[name][c] = v
    book.save(p)
    test(100)
    name,c = next(k for k in missing if values[k])
    other = next(k for k in missing if k[0]==name and values[k]!=values[name,c])
    for value in (None,missing[name,c]+"+1","=("+missing[name,c][1:]+")*1000+1000",missing[other]):
        book[name][c] = value
        book.save(p)
        test(0)
    return dict(passed=8,targets=len(missing))

def book_path(name):
    return next((ROOT/"ShuMaster/source"/name/"environment").rglob("*.xlsx"))


def gdp_prepare(w):
    import openpyxl
    import io
    import zipfile
    # Freeze ZIP and core-property timestamps so successive runs have identical inputs.
    data = io.BytesIO()
    openpyxl.load_workbook(book_path("weighted-gdp-calc"), keep_links=False).save(data)
    with zipfile.ZipFile(data) as source, zipfile.ZipFile(w/"gdp.xlsx", "w") as dest:
        for name in sorted(source.namelist()):
            payload = source.read(name)
            if name == "docProps/core.xml":
                payload = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>2000-01-01T00:00:00Z", payload)
            dest.writestr(zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED)
    return candidates(2)[-1]["题面或任务说明"] + """
离线限定版。实际年份在 Task 第9行（原文第10行为空），Data 第4行。原名保存。
为避免执行提交文件，仅评以下规范公式结构，不接受静态值或其它等价写法。
双条件查找用 INDEX(Data!H21:M40,MATCH(本行D列,Data!B21:B40,0),MATCH(本列第9行,Data!H4:M4,0))。
净出口占比按 (出口-进口)/GDP*100，统计用 MIN、MAX、MEDIAN、AVERAGE、PERCENTILE（0.25、0.75）。
第50行用 SUMPRODUCT(占比范围,GDP范围)/SUM(GDP范围)。逐列引用连续六行，单元格可用 $ 锚定。
保留两表其它数据和格式。"""


def gdp_formulas():
    out = {}
    for c in "HIJKL":
        for start in (12,19,26):
            for r in range(start,start+6):
                out[c+str(r)] = f"=INDEX(Data!H21:M40,MATCH(D{r},Data!B21:B40,0),MATCH({c}9,Data!H4:M4,0))"
        for r in range(12,18):
            out[c+str(r+23)] = f"=({c}{r}-{c}{r+7})/{c}{r+14}*100"
        v, z = f"{c}35:{c}40", f"{c}26:{c}31"
        for i,f in enumerate(["MIN","MAX","MEDIAN","AVERAGE","PERCENTILE","PERCENTILE"]):
            arg = ["","","","",",0.25",",0.75"][i]
            out[c+str(42+i)] = f"={f}({v}{arg})"
        out[c+"50"] = f"=SUMPRODUCT({v},{z})/SUM({z})"
    return out


def safe_book(p):
    import openpyxl
    import zipfile
    from xml.etree.ElementTree import ParseError
    if not p.is_file() or p.is_symlink() or p.stat().st_size>3000000:
        return None
    try:
        with zipfile.ZipFile(p) as z:
            if (sum(x.file_size for x in z.infolist())>8000000 or
                    any(x.lower().endswith(".bin") or "externallinks" in x.lower() for x in z.namelist())):
                return None
        return openpyxl.load_workbook(p,keep_links=False)
    except (zipfile.BadZipFile, ParseError, ValueError, KeyError, TypeError, IndexError, OSError, SyntaxError):
        return None


def gdp_grade(w):
    import openpyxl
    base = openpyxl.load_workbook(book_path("weighted-gdp-calc"))
    book = safe_book(w/"gdp.xlsx")
    bad = dict(score=0,detail="工作簿、原表或公式结构不符")
    if not book or book.sheetnames!=base.sheetnames:
        return bad
    expected = gdp_formulas()
    for orig,s in zip(base,book):
        if s.tables or s.merged_cells!=orig.merged_cells:
            return bad
        for cell in set(orig._cells)|set(s._cells):
            old,new = orig.cell(*cell),s.cell(*cell)
            k = new.coordinate
            if old._style!=new._style and (old.has_style or new.has_style):
                return bad
            if s.title=="Task" and k in expected:
                formula = str(new.value).upper().replace("'DATA'!","DATA!")
                formula = re.sub(r"(?<![A-Z0-9])\$?([A-Z])\$?([0-9]+)\b",r"\1\2",formula)
                if new.data_type!="f" or formula.replace(" ","")!=expected[k].upper():
                    return dict(score=0,detail=k+" 公式结构不符")
            elif old.value!=new.value or old.data_type!=new.data_type:
                return bad
    return dict(score=100,detail="155 个公式与数据源通过规范结构检查")


def gdp_test(w,test):
    import openpyxl
    p = w/"gdp.xlsx"
    book = openpyxl.load_workbook(p)
    p.write_bytes(b"")
    test(0)
    s = book["Task"]
    for k,f in gdp_formulas().items():
        s[k] = f
    book.save(p)
    test(100)
    # Recalculate independently from the original series codes and year columns.
    d = list(book["Data"].values)
    src = {r[1]:r for r in d[20:40] if r[1]}
    weighted = []
    for year in range(2019,2024):
        col = d[3].index(year)
        x,y,z = [[src[s[f"D{r}"].value][col] for r in range(i,i+6)] for i in (12,19,26)]
        v = [(a-b)/c*100 for a,b,c in zip(x,y,z)]
        mean = sum(i*j for i,j in zip(v,z))/sum(z)
        if abs(mean-100*(sum(x)-sum(y))/sum(z))>1e-8:
            raise AssertionError(year)
        weighted.append(round(mean,6))
    if any(abs(x-y)>.5 for x,y in zip(weighted,[12.2,6.8,15.6,22.3,14.9])):
        raise AssertionError(weighted)
    for k,f in [("H12",s["I12"].value),("H35","=(H12-H19)/H26"),("H42",None),
                ("H50",12.2),("H36",s["H35"].value)]:
        old = s[k].value
        s[k] = f
        book.save(p)
        test(0)
        s[k] = old
    return dict(passed=8,weighted=weighted)

def rec_files(t):
    size = t["source_id"].split("/")[0]
    if size == "small":
        return [RAW / (i+".bin") for i in ("4cc23faabcd788c0b1fd9dc6", "e034dda5a4ca390ebeb986e8", "cf5b7d2b6a4b21b30a5b989e")]
    return [DATA / f"{size}-{key}.parquet" for key in ("payouts","bank_statements","truth_payout_bank")]


def rec_prepare(t,w):
    ext = ".csv" if t["source_id"].startswith("small") else ".parquet"
    for path,name in zip(rec_files(t),("payouts","bank_statements")):
        shutil.copyfile(path,w/(name+ext))
    return ("RecBench A/B 结算对账。按结算参考号、实体、币种、最小货币单位金额及到账时间等核对 payouts 和 bank_statements，"
            "为公开结算单匹配入账流水。可留空，不得重复使用 ID。提交 UTF-8 pairs.csv，首行为 payout_id,stmt_line_id，"
            "后续每行一对。正确配对的集合 F1 × 100，未知或重复 ID 整份无效。")


@lru_cache(1)
def rec_key(size):
    import numpy as np
    import pyarrow.csv as pcsv
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    def load(path,cols):
        if path.suffix == ".bin":
            return pcsv.read_csv(path).select(cols)
        return pq.read_table(path,columns=cols)
    p,b,g = rec_files(dict(source_id=size))
    cols = ["payout_id","stmt_line_id"]
    payouts = load(p,cols[:1])[0].combine_chunks()
    bank = load(b,cols[1:])[0].combine_chunks()
    truth = load(g,cols)
    truth = truth.filter(pc.is_in(truth[0], value_set=payouts))
    if (len(truth)!=len(payouts) or pc.count_distinct(truth[0]).as_py()!=len(payouts)
            or pc.count_distinct(truth[1]).as_py()!=len(payouts)
            or pc.count_distinct(bank).as_py()!=len(bank)):
        raise RuntimeError("结算真值不唯一")
    idx = pc.index_in(truth[1], value_set=bank)
    if idx.null_count:
        raise RuntimeError("缺流水")
    return truth.combine_chunks(),bank,np.asarray(idx)


def rec_grade(t,w):
    import numpy as np
    import pyarrow as pa
    import pyarrow.csv as pcsv
    import pyarrow.compute as pc
    g,bank,expected = rec_key(t["source_id"])
    bad = dict(score=0,detail="缺交、格式、未知或重复 ID")
    p = w/"pairs.csv"
    if not p.is_file() or p.is_symlink() or p.stat().st_size>len(g)*80:
        return bad
    try:
        a = pcsv.read_csv(p)
    except pa.ArrowInvalid:
        return bad
    if (a.column_names!=g.column_names or not 0<len(a)<=len(g)
            or any(c.type!=pa.string() or pc.count_distinct(c).as_py()!=len(a) for c in a.columns)):
        return bad
    x = pc.index_in(a[0], value_set=g[0])
    y = pc.index_in(a[1], value_set=bank)
    if x.null_count or y.null_count:
        return bad
    hits = int(np.count_nonzero(expected[np.asarray(x)]==np.asarray(y)))
    return dict(score=200*hits/(len(a)+len(g)),detail=f"正确 {hits}，提交 {len(a)}，应配 {len(g)}")


def rec_test(t,w,test):
    import pyarrow.csv as pcsv
    g,_,_ = rec_key(t["source_id"])
    p = w/"pairs.csv"
    pcsv.write_csv(g,p)
    test(100)
    with p.open("rb") as f:
        header,x,y = [f.readline() for _ in range(3)]
    p.write_bytes(header+x+x)
    test(0)
    p.write_bytes(header+x.split(b",")[0]+b","+y.split(b",")[1])
    test(0)
    p.write_bytes(header+x)
    test(200/(len(g)+1))
    return dict(passed=5,pairs=len(g))
