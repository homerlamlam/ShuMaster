"""Offline candidate graders. Reads JSON values, never executes submissions."""
from pathlib import Path
import os,sys
if __name__=='__main__':os.chdir(Path(__file__).resolve().parent)
from gaps import *
sys.path.insert(0,'pkg')
import pyarrow as pa,pyarrow.parquet as pq, math,datetime as dt,statistics,ast
from functools import lru_cache
from collections import defaultdict,Counter
@lru_cache(None)
def asset(k,end):return path(link(k,next(s for s in selected(k)if s.endswith(end))))
@lru_cache(None)
def solar():
 a=pa.ipc.open_stream(asset('SCI09','arrow')).read_all().to_pylist()
 return {x['item_id']:x['target']for x in a},min(20,max(1,math.ceil(.1*min(len(x['target'])for x in a)/30)))
@lru_cache(None)
def texts():
 return {a['uid']:a for a in pq.read_table(asset('SEC03','parquet')).to_pylist()}
def spans(i):
 a=texts()[i];t=a['text'];es={x['entity']for x in ast.literal_eval(a['entities'])if x['entity']}
 if not es or any(e not in t for e in es):raise ValueError('标签无法对齐')
 return t,{j for e in es for m in re.finditer(re.escape(e),t)for j in range(*m.span())}
def nab(i):
 f='data/realKnownCause/'+i+'.csv'
 return list(csv.DictReader(asset('SEC01',f).open())),[[dt.datetime.fromisoformat(e)for e in w]for w in json.loads(asset('SEC01','windows.json').read_bytes())[f[5:]]]
def grade(key,a,window=0):
 k,i=key.split(':',1)
 if k=='IND08':
  d=json.loads(asset(k,'/'+i+'.json').read_bytes());ops=defaultdict(set);machines=defaultdict(list)
  for e in d['operations']:ops[str(e['operation'])].add((e['machine'],e['duration']))
  if not isinstance(a,dict)or a.keys()!=ops.keys():raise ValueError('工序集合不符')
  for n,v in a.items():
   if type(v)!=list or len(v)!=3 or not all(type(x)==int for x in v):raise ValueError('工序格式')
   s,t,m=v
   if s<0 or (m,t-s)not in ops[n]:raise ValueError('机器或工时')
   machines[m].append((s,t))
  for l in machines.values():
   l.sort()
   if any(x[1]>y[0]for x,y in zip(l,l[1:])):raise ValueError('机器冲突')
  if any(a[str(e['before'])][1]>a[str(e['after'])][0]for e in d['precedences']):raise ValueError('违反前序')
  return dict(feasible=True,makespan=max(t for s,t,m in a.values()))
 if k=='SCI09':
  ys,w=solar()
  if not 0<=window<w or type(a)!=list or len(a)!=30 or not all(type(x)in(int,float)and math.isfinite(x)for x in a):raise ValueError('窗口号或预测格式')
  y=ys[i];t=len(y)-30*(w-window)
  return dict(window=window,mae=statistics.mean(abs(x-z)for x,z in zip(a,y[t:t+30])))
 if k=='SEC01':
  rows,windows=nab(i)
  if type(a)!=list or any(type(j)!=int or not 0<=j<len(rows)for j in a)or len(set(a))!=len(a):raise ValueError('告警行号')
  times=[dt.datetime.fromisoformat(rows[j]['timestamp'])for j in a]
  return dict(false_positive_points=sum(not any(l<=t<=h for l,h in windows)for t in times),missed_windows=sum(not any(l<=t<=h for t in times)for l,h in windows),windows=len(windows))
 if k=='SEC03':
  t,g=spans(i)
  if type(a)!=str or len(a)!=len(t):raise ValueError('需等长文本，以 █ 遮盖')
  m={j for j,c in enumerate(a)if c=='█'}
  return dict(missed_chars=len(g-m),overmasked_chars=len(m-g),other_edits=sum(x!=y and y!='█'for x,y in zip(t,a)))
 raise ValueError('未适配的来源')
def test():
 count=Counter()
 for r in tab('七项补缺逐条核对.csv'):
  k,i=r[1].split(':',1);key=r[1]
  if r[5].startswith('暂缓'):continue
  if k=='IND08':
   a=json.loads(P(i+'.schedule.json').read_bytes());assert grade(key,a)['feasible']
   for b in [{},{**a,'0':[0,0,-1]},{j:[0,t-s,m]for j,(s,t,m)in a.items()}]:
    try:grade(key,b)
    except ValueError:continue
    raise AssertionError(key)
  elif k=='SEC03':
   t,g=spans(i);masked=''.join('█'if n in g else c for n,c in enumerate(t))
   assert not any(grade(key,masked).values())and grade(key,t)['missed_chars']and grade(key,'█'*len(t))['overmasked_chars']
  elif k=='SEC01':
   z,w=nab(i);assert grade(key,[])['missed_windows']==len(w)and grade(key,list(range(len(z))))['false_positive_points']
  elif k=='SCI09':
   ys,w=solar();y=ys[i]
   for j in range(w):
    t=len(y)-30*(w-j);a=y[t:t+30];assert grade(key,a,j)['mae']==0 and grade(key,[u+1 for u in a],j)['mae']>.99
  else:continue
  count[k]+=1
 assert sum(count.values())==5145
 print(count)
if __name__=='__main__':
 if sys.argv[1:]==['--test']:test()
 else:
  f=P(sys.argv[2])
  if f.stat().st_size>8000000:raise ValueError('文件过大')
  print(json.dumps(grade(sys.argv[1],json.loads(f.read_bytes()),int(sys.argv[3])if len(sys.argv)>3 else 0)))
