"""Materialize local audit details outside Git. Never expose this file's output to candidates."""
import json
import tempfile
from pathlib import Path
import adapter as a


def detail(t):
    uid = t["source_id"]
    kind = t["kind"]
    with tempfile.TemporaryDirectory(dir=a.DATA) as d:
        prompt = a.prepare(t["id"],Path(d))
    if kind=="ss":
        _,_,targets,values = a.ss_key(uid)
        answer = {sheet+"!"+cell:[f,values[sheet,cell]] for (sheet,cell),f in targets.items()}
        source = "verified.zip / Financial_Model / "+uid
    elif kind=="rec":
        p,b,g = a.rec_files(t)
        source = [str(p),str(b)]
        answer = dict(file=str(g),filter="payout_id in payouts",method="200 * hits / (submitted + visible truth)")
    elif kind=="gdp":
        source = str(a.book_path("weighted-gdp-calc"))
        answer = a.gdp_formulas()
    else:
        source = {"ar":"7f851889ca31bc6301e345c6.bin","macro":"macro.parquet",
                  "tat":t["source_url"],"inv":uid+".md"}.get(kind)
        answer = a.ref(t)
    return dict(t,prompt=prompt,source=source,reference=answer)


if __name__=="__main__":
    with (a.DATA/"details.jsonl").open("w",encoding="utf8") as f:
        for task in a.tasks().values():
            print(json.dumps(detail(task),ensure_ascii=False),file=f)
