from collect import *
import collections,itertools,gzip,base64
def rows(name):return itertools.islice(csvrows(OUT/name),1,None)
def secure(s):return "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s
expected={r[0]+':'+r[2]:(r[4],r[6],r[10]) for r in rows('../第三方逐题目录/全部逐题与样本.csv')}
assert len(expected)==143671
for r in sbrows():expected['SB:'+r[3]]=(r[0],'任务',None)
assert len(expected)==143752
D=json.loads(read(T/'检索配置.json'));queues=D['queues']
stats=collections.defaultdict(collections.Counter)
hist=collections.Counter();bucket=collections.defaultdict(set);valid=set();work=set();kept=set();top=set()
for r in rows('全量逐题结论.csv'):
 uid,b,q,t,why,ar,c,sub,tag,n,k,i,kind=r[:13]
 assert uid in expected and uid not in valid and len(r)==46,uid
 cc,ct,url=expected[uid]
 assert (cc,ct)==(c,kind) and (not url or url==r[40]) and D['topics'][c]==[ar,c,sub]
 assert r[40].startswith('https://') and r[25].startswith('https://') and (not r[27] or r[28].startswith('https://'))
 assert all(r[j] for j in [4,6,8,11,12,13,14,15,16,21,22,23,24,25,26,29,30,33,39,40])
 assert len(why)>=19 and all(secure(s)==s for s in r)
 assert int(t)==sum(map(int,r[17:21]))
 assert (q in queues[:4])==(b=='保留')
 assert all(not r[j] or r[j] in expected for j in (34,35,36))
 if r[43]:hist[q]+=1
 if b=='保留':
  kept.add(uid)
  assert r[23]!='限研究或非商业'
 if q=='优先复核':
  top.add(uid)
  assert int(t)>=36 and int(r[18])>=10 and not r[35] and not r[36]
 if kind in ('任务','评审','待核'):work.add(uid)
 for key in (k,c,ar,'*'):
  cnt=stats[key]
  cnt['总数']+=1;cnt[b]+=1;cnt[q]+=1;cnt['任务型保留']+=q in queues[:2];cnt['已比对']+=r[38]=='已比对';cnt['同文']+=bool(r[35]);cnt['近似']+=bool(r[36]);cnt['限研究或非商业']+=r[23]=='限研究或非商业'
 valid.add(uid)
assert set(expected)==valid and sum(hist.values())==30
print('全表核对通过。来源与定位逐项匹配，唯一编号、原因、能力、分数、引用和下一步均已检查。')
for name,selection in [('保留清单',kept),('工作任务与评审结论',work),('优先复核',top)]:
 items=[r[0]for r in rows(name+'.csv')]
 assert len(items)==len(set(items)) and set(items)==selection
 print(name,len(items),'条，集合一致。')
for name,idx,amount in [('来源汇总',0,40),('68专项汇总',1,68),('8领域汇总',0,8)]:
 f=csvrows(OUT/(name+'.csv'));header=next(f);z=list(f);assert len(z)==amount
 assert sum(int(r[header.index('总数')]) for r in z)==len(expected)
 for r in z:
  cur=stats[r[idx]]
  for key in ('总数','保留','淘汰','任务型保留','限研究或非商业','已比对','同文','近似',*queues):assert cur[key]==int(r[header.index(key)])
 print(name,len(z),'行，与全表逐项一致。')
assert not stats['OQ']['总数']
for u,v,t,s,a in rows('重复与近似对照.csv'):
 assert u!=v and u in valid and v in valid
 if '代表题' in a:assert u not in kept and v in kept
 if s:assert .82<=float(s)<=1
print('重复与近似指向有效。代表题在保留清单。')
html=read(OUT/'首轮筛选逐题检索.html')
blob=base64.b64decode(html.split('application/octet-stream">')[1].split('</script>')[0])
assert blob==(T/'检索数据.gz').read_bytes()
shared,web=json.loads(gzip.decompress(blob))
assert len(web)==len(expected)
L={r[0]:r for r in web}
for a in rows('全量逐题结论.csv'):
 r=L[a[0]]
 assert a[1]==('保留' if r[2]<4 else '淘汰') and a[2]==queues[r[2]] and a[3]==str(r[3]) and a[4]==secure(r[6]) and a[40]==r[16]
 assert a[23:31]==[secure(y)for y in shared[r[12]]]
print('页面内嵌数据与逐题 CSV 的编号、结论、分数、原因、来源和核查信息一致。')
for name in ['优先复核.csv','全量逐题结论.csv','工作任务与评审结论.csv','保留清单.csv','8领域汇总.csv','68专项汇总.csv','来源汇总.csv','重复与近似对照.csv','首轮筛选逐题检索.html']:
 print(hashlib.file_digest((OUT/name).open('rb'),'sha256').hexdigest(),name)
