"""Independent, read-only recomputation of a small set of public workbook references."""
from collections import Counter
from io import BytesIO
import json, re
import openpyxl
from verify_sheet_reference import DATA, SNAPSHOT, cases
from method.audit_sheet_candidates import probe

def table(w, n, col, start=1):
    return list(w[n].iter_rows(min_row=start,max_col=col,values_only=True))

def trim(a):
    while a and not any(x is not None for x in a[-1]):a.pop()
    return a

def check(i,s,g):
    if i=='178-22':
        lines=table(s,'Sheet1',3)
        want=[(None,)*3,lines[0]]+[r for r in lines[1:] if r[1]=='TELIVISION' or r[2] in ('CLASS III','CLASS IV')]
        return want,trim(table(g,'Sheet2',3))
    if i=='341-14':
        want=[]
        for a,b in table(s,'problem',2):
            if a is None: continue
            for n in str(b).splitlines() if b is not None else ['']:
                want.append((a,int(n) if n else None))
        return want,trim(table(g,'result',2))
    if i=='280-17':
        data=table(s,'Sheet1',2)
        last={k:pos for pos,(_,k) in enumerate(data)}
        return [data[pos] for pos in sorted(last.values())],trim(table(g,'Sheet1',2))
    if i=='28-7':
        want=[];skip=False
        for row in table(s,'Sheet1',3):
            if str(row[0]).startswith('400-'):skip=str(row[0]).endswith('-A')
            if not skip:want.append(row)
        return trim(want),trim(table(g,'Sheet1',3))
    if i=='453-49':
        supply=table(s,'Sheet2',13,2)
        remain=[r[10]for r in supply];want=[]
        for row in table(s,'Sheet1',22,2):
            product,need=row[0],row[-1]
            batches=sorted((r[-1],n,r[4])for n,r in enumerate(supply) if r[0]==product)
            for day,n,batch in batches:
                use=min(need,remain[n])
                if use>0:
                    want.append((product,batch,use))
                    need-=use;remain[n]-=use
        return want,trim(table(g,'Result',3,2))
    if i=='23-24':
        data=table(s,'Sheet1',9)
        exclude={r[8]for r in data if r[8] is not None}
        return trim([r[:5]for r in data if r[0] not in exclude]),trim(table(g,'Sheet1',5))
    if i=='433-47':
        data=table(s,'Sheet1',9)
        lo,hi=data[-2:]
        want=[]
        for row in data[1:-3]:
            vals=list(row[1:6]);bal=row[-1]
            for j in (range(5) if bal>=0 else reversed(range(5))):
                if vals[j]==0:continue
                delta=min(bal,hi[j+1]-vals[j]) if bal>0 else max(bal,lo[j+1]-vals[j]) if bal<0 else 0
                vals[j]+=delta;bal-=delta
            want.append((*vals,bal))
        return want,[(*r[1:6],r[-1])for r in table(g,'Sheet1',9)[1:-3]]
    if i=='560-12':
        counts=Counter(r[1]for r in table(s,'工作表1',4,2) if r[1] is not None)
        return [('ITEM','Qty')]+[(k,counts[k])for k in ('A006','A004','A005')],list(g['工作表1'].iter_rows(min_row=3,max_row=6,min_col=9,max_col=10,values_only=True))
    if i=='585-41':
        row=table(s,'Sheet1',8)[0]
        return [float(re.sub('[^0-9.]','',str(x)))for x in row],[float(x)for x in table(g,'Sheet1',8)[0]]
    if i=='260-16':
        rows=table(s,'Sheet1',6)
        want=table(s,'Not Verified',6)+[r for r in rows if r[4]=='No']
        return want,trim(table(g,'Not Verified',6))
    raise ValueError(i)

VERIFIED={'178-22','341-14','28-7','280-17','23-24','433-47','560-12','585-41'}
FULL={'453-49','260-16'}
if __name__=='__main__':
    results=[]
    for f in sorted(SNAPSHOT.glob("*.tar.gz")):
        for i,n,t,b,gold in cases(f):
            if i not in (VERIFIED if t["version"]=="verified" else FULL):continue
            s,g=[openpyxl.load_workbook(BytesIO(x),data_only=True)for x in (b,gold)]
            r=dict(id=i,case=n)
            try:
                x,y=check(i,s,g)
                r.update(expected=len(x),stored=len(y),different=sum(a!=b for a,b in zip(x,y))+abs(len(x)-len(y)),exact=x==y)
                if i=='260-16':
                    for j in range(s['Sheet1'].max_row,1,-1):
                        if s['Sheet1'].cell(j,5).value=="No":s['Sheet1'].delete_rows(j)
                    out=BytesIO();s.save(out)
                    r['deletion_without_move_passes']=probe(out.getvalue(),gold,t['answer_position'])["unchanged"]
            except Exception as exc:
                r["error"]=type(exc).__name__
            results.append(r)
            print(r)
    assert len(results)==14
    (DATA/'独立业务规则核对.json').write_text(json.dumps(results,indent=1),'utf8')
