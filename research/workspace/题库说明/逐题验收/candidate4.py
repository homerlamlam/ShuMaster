"""Offline diagnostics only. Never evaluate an uploaded script."""
import os
from pathlib import Path
if __name__=='__main__':os.chdir(Path(__file__).resolve().parent)
from fetch4 import *
from fin4 import ar
from decimal import Decimal
from functools import lru_cache
INDEX={r[1]:r for r in json.loads(P('gap4.json').read_bytes())}
@lru_cache(None)
def financial():return {x['task_id']:x for l in path(ar('test.txt')).open('rb') for x in json.loads(l)['instances']}
def table(data):
 rows=[[c.strip()for c in s.strip().strip('|').split('|')]for s in data.splitlines()if '|'in s]
 if not rows or rows[0]!=['项目','2022','2023']or len(rows)<3 or not all(re.fullmatch(':?-+:?',c)for c in rows[1]):raise ValueError('须按项目、2022、2023三列提交')
 d={}
 for n,a,b in rows[2:]:
  if n in d:raise ValueError('重复行')
  d[n]=tuple(Decimal(x.replace(',',''))for x in [a,b])
 return d
def pkg(u):return {(x['name'],x.get('versionInfo',''))for x in json.loads(path(u).read_bytes()).get('packages',[])if x.get('name')}
@lru_cache(None)
def pairs():
 def rows(n):return csv.DictReader(raw4('RC4','small/csv/'+n+'.csv').open(encoding='utf-8-sig'))
 allowed={x['payout_id'] for x in rows('payouts')}
 return {(x['payout_id'],x['stmt_line_id'])for x in rows('truth_payout_bank')if x['payout_id']in allowed}
@lru_cache(None)
def pii():return {str(x['id']):x for x in map(json.loads,raw4('PI4','data/test.jsonl').open('rb'))if x['lang']=='zh'}
def grade(key,answer):
 s,i=key.split(':',1);r=INDEX[key]
 if r[5]=='暂缓':raise ValueError('当前未通过材料复核')
 if s=='FinAR':
  return table(financial()[i]['ground_truth'])==table(answer)
 if s=='SBOM-QA':
  a,b=map(pkg,r[7:9])
  return set(answer)=={'only_reference','only_tool'}and all(len(answer[q])==len(g)and set(map(tuple,answer[q]))==g for q,g in [('only_reference',b-a),('only_tool',a-b)])
 if s=='PIIMark':
  x=pii()[i];t=x['text']
  if type(answer)!=str or len(answer)!=len(t):return False
  indices={j for j,c in enumerate(answer)if c=='█'and t[j]!=c}
  gold={j for e in x['gold']for j in range(e['start'],e['end'])}
  return indices==gold and all(c==t[j]or c=='█' for j,c in enumerate(answer))
 if s=='RecBench':
  p=set(map(tuple,answer))
  if len(p)!=len(answer)or len({a for a,b in p})!=len(p):raise ValueError('重复配对')
  g=pairs();n=len(g&p)
  return dict(precision=n/len(p)if p else 0,recall=n/len(g),pairs=len(p))
def selftest():
 from collections import Counter
 c=Counter()
 for key,r in INDEX.items():
  if r[5]=='暂缓':continue
  s,i=key.split(':',1)
  if s=='FinAR':
   g=financial()[i]['ground_truth'];assert grade(key,g)
   bad='|项目|2022|2023|\n|---|---|---|\n'+'\n'.join(f'|{n}|{b}|{a}|'for n,(a,b)in table(g).items());assert not grade(key,bad)
  elif s=='SBOM-QA':
   a,b=map(pkg,r[7:9]);g=dict(only_reference=list(b-a),only_tool=list(a-b));assert grade(key,g)and not grade(key,dict(only_reference=[],only_tool=[]))
  elif s=='PIIMark':
   x=pii()[i];text=x['text'];g={j for e in x['gold']for j in range(e['start'],e['end'])}
   ref=''.join('█'if j in g else v for j,v in enumerate(text))
   assert grade(key,ref)and not grade(key,'█'*len(text)if ref!='█'*len(text)else text),key
  else:
   assert grade(key,list(pairs()))['precision']==1 and grade(key,[])['recall']==0
  c[s]+=1
 print(c)
if __name__=='__main__':
 if sys.argv[1]=='--test':selftest()
 else:print(grade(sys.argv[1],json.loads(P(sys.argv[2]).read_bytes())))
