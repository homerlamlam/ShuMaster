"""Offline acceptance, including frozen NASA evidence. Run from this folder."""
import ast
from collections import Counter
import re
import sys
import adapter as a


def budget_audit():
    import openpyxl
    path = a.book_path("xlsx-recover-data")
    book = openpyxl.load_workbook(path)
    source = path.parents[1]/"verifier/test_outputs.py"
    refs = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(a.read(source)).body
            if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
            and n.targets[0].id in ("BUDGET_VALUES","GROWTH_VALUES")}
    main,_,_,growth = book.worksheets
    for k,v,_ in refs["BUDGET_VALUES"]:
        assert main[k].value == "???"
        main[k] = v
    for row in list(main.values)[3:13]:
        assert sum(row[1:10]) == row[10]
    def avg(col,end):
        vals = [main[f"{col}{i}"].value for i in range(8,end+1)]
        return round(sum(vals)/len(vals),1)
    assert growth["B8"].value=="???"
    assert [v for k,v,_ in refs["GROWTH_VALUES"] if k=="B8"]==[avg("B",12)]==[7444.4]
    assert avg("B",13)==7610.3
    for col in "CDEFGHIJ":
        assert avg(col,13)==growth[col+"8"].value!=avg(col,12)
    print("NASA B8 review only",avg("B",12),avg("B",13))


if __name__=="__main__":
    budget_audit()
    rows = a.tasks()
    assert len(rows)==562
    assert all(re.fullmatch("fin-[a-z0-9-]+",k) and v["status"]=="ready" for k,v in rows.items())
    print(Counter(t["topic"] for t in rows.values()),flush=True)
    seen = set()
    count = 0
    for uid,t in rows.items():
        if "--quick" in sys.argv and (t["kind"] in seen or t["kind"] in ("ss","gdp")):
            continue
        result = a.selftest(uid)
        if result!=t["validation"]:
            raise AssertionError((uid,result))
        count += result["passed"]
        seen.add(t["kind"])
    print("checks",count)
