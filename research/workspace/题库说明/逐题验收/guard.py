from sheet import *
from io import BytesIO
from openpyxl import load_workbook
from openpyxl.utils import range_boundaries
def values(b):
 w=load_workbook(BytesIO(b),data_only=True)
 return {s.title:{(c.column,c.row):c.value for c in s._cells.values()if c.value is not None}for s in w}
def guard(source,gold,submitted,area):
 # Report differences for review without altering the upstream score.
 ranges=[]
 for spec in area.split(','):
  name,rect=spec.split('!')if '!'in spec else (next(iter(gold)),spec)
  ranges.append((name.strip("'"),*range_boundaries(rect.strip("'"))))
 def inside(n,k):return any(n==s and a<=k[0]<=c and b<=k[1]<=d for s,a,b,c,d in ranges)
 issues=[]
 for n in source.keys()&gold.keys():
  if n not in submitted:issues.append((n,'missing'));continue
  for k in source[n].keys()|submitted[n].keys():
   if not inside(n,k)and source[n].get(k)==gold[n].get(k)and source[n].get(k)!=submitted[n].get(k):issues.append((n,k))
 return issues
def test(item):
 i,n,row,inp,gold=item;area=row['answer_position'];a,b=map(values,[inp,gold])
 assert not guard(a,b,b,area)
 c={s:L.copy()for s,L in b.items()}
 s=next((s for s in a if s in b))
 pt=(16384,1048576)
 c[s][pt]='extra'
 assert guard(a,b,c,area)
 # Alter a pre-existing stable cell, if one exists outside the target.
 stable=False
 for s,L in a.items():
  if s not in b:continue
  for k,t in L.items():
   if b[s].get(k)==t:
    c={name:v.copy()for name,v in b.items()};c[s][k]='changed'
    if guard(a,b,c,area):stable=True;break
  if stable:break
 return [i,n,stable]
if __name__=='__main__':
 sel={r[5][3:]for r in R if r[5].startswith('SS:')}
 ver={r[0][3:]:r[6] for r in tab('../选题实证/表格912题复核.csv')}
 with cf.ProcessPoolExecutor(3)as pool:
  for p in v.SNAPSHOT.glob('*.tar.gz'):
   for x in pool.map(test,(a for a in v.cases(p)if a[0]in sel and a[2]['version']==ver[a[0]])):print(json.dumps(x),flush=True)
