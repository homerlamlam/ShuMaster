from pathlib import Path as P
s=P('sabtest5.py').read_text(encoding='utf-8-sig').replace("gold+'\\nunexpected","gold.rstrip()+'\\nunexpected").replace("   data.append(scope['eval']())","""   score=scope['eval']()
   rows=list(csv.reader(io.StringIO(pred)));ref=list(csv.reader(io.StringIO(gold)))
   ids=lambda a:[r[0]for r in a[1:]if r]
   guard=bool(rows and rows[0]==ref[0]and len(rows)==len(ref)and sorted(ids(rows))==sorted(ids(ref))and len(set(ids(rows)))==len(rows)-1)
   data.append([score,guard])""")
P('sabfinal5.py').write_text(s)
