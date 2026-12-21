from grab import *
import subprocess,urllib.parse,collections
def match(k,h):
 for root in ('../外部题库','../首轮筛选/复核','repo'):
  p=P(root)/k
  if not (p/'HEAD').exists():continue
  z=subprocess.run(['git','--no-lazy-fetch','-C',str(p),'ls-tree','-r','-z',h],capture_output=True)
  if not z.returncode:return {l.split('\t',1)[1]:l.split('\t',1)[0].split()[-1] for l in z.stdout.decode('utf8').split('\0')if l}
 return {}
urls={}
for r in R:
 for u in r[13:15]:urls[u]=r[5].split(':')[0]
for key,L in json.loads(P('extras.json').read_bytes()).items():
 for u in L:urls[u]=key.split(':')[0]
for r in json.loads(P('gapout.json').read_bytes()):
 for u in r[7:9]:urls[u]='FU' if 'SalesforceAIResearch'in u else r[1].split(':')[0]
for u in jobs():
 if u not in urls and 'github.com/'in u:
  h=u.split('/blob/')[1][:40];urls[u]=next((k for k,x in tree.items()if x[0]==h),'')
cache={};records=[]
for u,k in urls.items():
 if not u.startswith('https://github.com/')or '/blob/'not in u:continue
 h,s=u.split('/blob/')[1].split('/',1);p=path(u)
 if (k,h)not in cache:cache[k,h]=match(k,h)
 oid=cache[k,h].get(urllib.parse.unquote(s),'')
 if k=='WE' and not p.exists():
  import zipfile
  with zipfile.ZipFile(next(P('../选题实证/上游快照').glob('WordEval*.zip')))as z:
   data=z.read('WordEval-'+h+'/'+s)
   assert hashlib.sha1(('blob '+str(len(data))+'\0').encode()+data).hexdigest()==oid
   p.write_bytes(data)
 if oid=='e69de29bb2d1d6434b8b29ae775ad8c2e48c5391'and not p.exists():p.touch()
 if not p.exists():state='未取或子模块'
 elif not oid:state='缺树映射'
 else:
  sha=hashlib.sha1(('blob '+str(p.stat().st_size)+'\0').encode())
  with p.open('rb')as f:
   while buf:=f.read(524288):sha.update(buf)
  state='匹配'if sha.hexdigest()==oid else '内容不同或大文件指针'
 records.append([k,u,oid,state])
print(collections.Counter(x[-1]for x in records))
with open('Git文件核对.csv','w',encoding='utf-8-sig',newline='')as f:
 w=csv.writer(f);w.writerow(['来源','原文件','Git对象','结果']);w.writerows(records)
