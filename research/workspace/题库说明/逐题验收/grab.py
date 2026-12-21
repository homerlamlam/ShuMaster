from pathlib import Path as P
import sys,csv,hashlib,json,requests,concurrent.futures as cf,re,os
def tab(p):return list(csv.reader(open(p,encoding='utf-8-sig',newline='')))[1:]
R=sum([tab('../第二轮精选/'+k+'精选.csv') for k in ['任务','盲评','诊断']],[])
tree=json.load(open('../首轮筛选/复核/证据/trees.json',encoding='utf8'))
def path(url):return P('raw')/(hashlib.sha256(url.encode()).hexdigest()[:24]+'.bin')
def fetch(url):
 p=path(url)
 if p.exists():return
 if url.startswith('https://github.com/'):link=url.replace('github.com','raw.githubusercontent.com').replace('/blob/','/')
 elif url.startswith('https://huggingface.co/datasets/'):link=url.replace('/blob/','/resolve/')
 else:return
 for i in range(2):
  try:
   with requests.get(link,stream=True,timeout=(10,90))as res:
    res.raise_for_status()
    with p.with_suffix('.part').open('wb')as out:
     for b in res.iter_content(262144):
      out.write(b)
      if out.tell()>900000000:raise ValueError('size')
   assert out.tell if False else p.with_suffix('.part').stat().st_size>0
   p.with_suffix('.part').replace(p);return
  except Exception as ex:err=str(ex)[:70]
 print('fail',url[:95],err,flush=True)
def jobs():
 for r in R:
  uid=r[5];k,i=uid.split(':',1);u,v=r[13:15]
  if k not in ('SS','WE'):yield u
  if v.startswith('https://'):yield v
  if k=='SK': yield u.split('/tasks/')[0]+'/skills/'+i.split('/')[1]+'/SKILL.md'
  if k=='TP':yield v.split('/evaluation/')[0]+'/database/'+i.split('/')[0]+'_ref_info.jsonl'
  if k=='WT':
   for s in tree[k][1]:
    if i in s and s.endswith('.xlsx'):yield u.split('/data/')[0]+'/'+s
  if k in ('TB','FV','AV'):
   base=u.rsplit('/',1)[0]
   for s in ('tests/test_outputs.py','tests/run_verifier.py','tests/test.sh','solution/solve.sh'):
    if (base+'/'+s).split('/',7)[-1] in tree[k][1]:yield base+'/'+s
def run(l):
 P('raw').mkdir(exist_ok=True)
 l=sorted(set(l),key=lambda s:(not 'huggingface.co' in s, s))
 print(len(l),flush=True)
 with cf.ThreadPoolExecutor(9)as pool:list(pool.map(fetch,l))
 print('complete',sum(path(u).exists() for u in l),flush=True)
if __name__=='__main__':run(jobs())
