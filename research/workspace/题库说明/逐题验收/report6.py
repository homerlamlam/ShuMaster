from grab import *
from collections import Counter,defaultdict
import zipfile
def lines(f):
 b=P(f).read_bytes()
 return b.decode('utf16'if b.startswith(b'\xff')else'utf-8-sig',errors='replace').splitlines()
def read(f,p=''):
 return [json.loads(x[len(p):])for x in lines(f)if x.startswith(p or '["')]
def idx(f,p=''):return {k:v for k,*v in read(f,p)}
def save(n,h,a):
 with open(n+'.csv','w',newline='',encoding='utf-8-sig')as f:csv.writer(f).writerows([h]+a)
old=tab('1342题最新状态.csv');S=tab('68专项逐题复验.csv')
header=next(csv.reader(open('1342题最新状态.csv',encoding='utf-8-sig')))

batch={r[4]for r in tab('748题逐题复验.csv')if r[7]=='保留待适配'}
cad=idx('cad6.log')
prior={r[4]for r in tab('判分问题复核.csv')}
M=[r for r in old if r[4]in batch]
extra=[r for r in old if r[4]in prior or r[4]in cad or r[4].startswith('WE:')or r[4].startswith('MF:')and r[7]=='暂停单独计分']
assert len(M)==655 and len(extra)==147
L={r[4]:r for r in M+extra}
assert len(L)==802
eng={r[4]for r in M if r[8]=='测试发现'}
assert len(eng)==151
sk=idx('skrun6.log');base={}
for f in [f'linux5/sk60_{i}.log'for i in range(18)]+['linux5/retrySK6.log','linux5/boltons6.log']:
 for k,v in idx(f,'BASE ').items():base[k]=(f,v)
assert len(base)==96
env={k:v for k,*v in json.loads(P('env6.json').read_bytes())}
shell=idx('linux5/smoke6.log','SHELL ');smoke=idx('linux5/smoke6.log','RESULT ')
pair=defaultdict(dict)
for t in ['project','second','third']:
 f='linux5/'+t+'6.log'
 for k,m,*v in read(f,'RESULT '):pair[k][m]=(f,v)
ad=idx('linux5/ad6f.log','TASK ')
fig={k:(f,v)for f in ['linux5/chart6.log','linux5/chart6b.log']for k,v in idx(f,'FIG ').items()}
deliv=idx('deliver6.log');pp=idx('pp6b.log');wps=idx('ppnative6.log');sci=idx('sci6.log');travel=idx('cost6.log');meas=idx('measure6b.log');pro=idx('pro6.log');av=idx('avtest6.log');assets=idx('assets5.log')
wt=idx('wt6.jsonl');we=idx('office5/wepdf.jsonl');D=json.loads(P('rows.json').read_bytes())
fix=defaultdict(list)
for k,*v in read('recheck6.log'):fix[k].append(v)
again={x.split()[0]for x in lines('repeat6.log')if x.endswith(' ok')}
sw=defaultdict(list)
for k,m,v in read('linux5/pairB.log','CASE '):sw[k].append(v[0])
lean=' '.join(lines('linux5/leanB.log'))
from formats5 import grid,words,z
w='case-atomic-42922114a9a3'
p,d=words[w];g,h=[grid(z.read(p+d[f]))for f in ('input_document','reference_document')]
assert g!=h and h[0][1]and not g[0][1]
assert all(not v[1]for v in idx('office6.log').values())
def trip(k):
 a=travel[k][0];assert a and all(x[1]==x[2] and x[4]=="rejected" for x in a)
 return '逐项核价 '+ '、'.join(x[0]+' '+str(x[2])for x in a)+'，未匹配项返回 '+str([x[3]for x in a])+'，新增单项名称核验均已拦截。'
wait='保留待适配';review='保留待复核';ok='保留可复判';pause='暂停单独计分'
for r in M:
 k=r[4];b=k.split(':')[0];state=wait
 if k in sk:
  guest,repo,n,o,size,sha=sk[k];f,(rc,t,a,bad,skip,err,detail,end)=base[k]
  kind='项目基线';file='skrun6.log + '+f
  res=f'{repo} 提交 {sha[:12]}，装载 {n}，略过 {o}。隔离基线退出 {rc}，收集 {t}，通过 {a}，失败 {bad}，跳过 {skip}，错误 {err}。'+('补依赖后首错即停。'if 'retry'in f else '')+(' / '.join(str(x[0])+' '+str(x[1])[:90]for x in detail[:2]) if detail else str(end)[:205])
  why=('优先排查 '+detail[0][0]+'。'if detail else '')+'保留项目测试，需补齐依赖并验证参考实现。基线失败不判作答错误。'
 elif b=='SK':
  assert k.endswith('add-uint-support')
  kind='镜像清单';file='tag6.log + project6/tag6.json';res='上游 AMD64 镜像 4bd2ea5e…，压缩层约 11.08 GB，源码无独立固定版本。';why='需按摘要拉取并展开镜像。当前无 Docker，磁盘余量不足以可靠展开。'
 elif k in env:
  docker,files,imports=env[k];kind='入口核验';file='env6.json + linux5/smoke6.log'
  res=f'项目文件 {len(files)}，构建指令 {len(docker)}，原测试入口语法退出 {shell[k][0]}。'
  why=r[10]+' 项目依赖线索 '+str(imports)[:110]
  if k in smoke:
   _,rc,t,a,msg=smoke[k];kind='隔离预检';res+=f'精简环境未作答首错检查退出 {rc}，通过 {a}/{t}。'+str(msg)[:148]
  elif k not in pair:res+='本次仅核对入口和依赖。'
  if k in pair:
   f,(rc,t,a,msg)=pair[k]['oracle'];_,(u,v,x,_)=pair[k]['untouched']
   file+=' + '+f;res+=f'断网项目环境未作答 {x}/{v}，参考 {a}/{t}，退出 {u}→{rc}。'
   if 'threejs-to-obj'in k:
    state=review;kind='适配对照';res+='原版仅 2/3，有限坐标完全相同时按零距离处理后通过。';why='需对近似网格及异常值与原距离函数交叉复核。';file+=' + linux5/project6.log'
   elif rc:
    state=pause;kind='参考异常';res+=str(msg)[:165];why='复核街区坐标断言和 /verifier 挂载，尚不能归因于原题。'
   else:
    assert a==t and t>0 and u==1 and x<v
    state=ok;kind='工程双对照';why='隔离环境原测试断言能区分参考与未作答，保留复判。路径和依赖已适配，未验完整官方镜像。'
 elif k in ad:
  n,errors,empty,ref,changed,drop,same,ans,neg,suf=ad[k]
  assert not errors
  file='linux5/ad6f.log';kind='模拟状态';res=f'原动作 {n} 步，空操作、参考动作、去末步、构造回答、否定前缀依次通过为 {[empty,ref,drop,ans,neg]}。'
  if empty:state=pause;why='未执行任务即可得分，暂停单独计分。'
  elif changed and ref and not drop:state=ok;why='原效用函数能区分模拟状态变化，限离线模拟环境复判。'
  else:state=pause;why='只读题否定前缀仍被接受，须补语义和矛盾检查。'
 elif k in fig:
  f,(n,size,valid)=fig[k];assert valid and size>0
  file='cm6.log + '+f;kind='图表复现';state=review;res=f'原脚本在 Linux 生成 {size} 字节 PDF，文件头和结束标记通过。';why='已复现出图，须继续对照参考图的数值、图形和布局。'
 elif k in deliv:
  n,t,match,valid,cut,cov,refs=deliv[k];assert match
  kind='交付检查';file='deliver6.log + office6.log';res=f'输入 {cut}，要求交付 {n}，量表 {t} 条，空交和空文件被拒。'+('原输入照交被拒。'if cut else '')
  if b=='GD':
   assert valid;res+=f'参考交付通过，重复交付被拒，负分项 {cov}。';why='保留原文件对照，文件通过不能代替逐条内容判分。'
  else:res+=f'量表类型数一致，依赖图关联输入 {cov}。';why='缺可独立复验的正例，当前只能拦截无效交付。'
 elif k in pp:
  t,a,c,u,pics,e,out=pp[k];file='pp6b.log + ppnative6.log + office6.log';kind='演示回放'
  res=('已找回 long_slides 原模板。'if 'Edit_PPT'in k else '')+f'{t} 轮，回读 {a}，原函数自测通过 {c}，前状态通过 {u}，图片占位 {pics}，WPS 页数 {wps[k][0]["slides"]}。'+(str(e)[:128]if e else '')
  if c==a==t and not u and not pics:state=review
  why='保留回放证据，仍缺 PowerPoint 原生核验。'+('需核查未通过轮次、前状态命中或占位图片。'if state==wait else '')
 elif k in sci:
  n,c,e=sci[k];file='sci6.log';kind='科学比较器';res=f'载入 {n} 项。扰动拒绝 {c.get("reject",0)}，仍匹配 {c.get("loose",0)}。'+str(c);why='需复核容差、上下文和其余分支，未运行完整候选解。'
 elif k in travel:
  file='cost6.log';kind='分项核价';res=trip(k);why='原价格可复现，仍需完整路线和约束对照。'
 elif k in av:
  name,sha,_=assets[k];assert hashlib.sha256(P(name).read_bytes()).hexdigest()==sha
  with zipfile.ZipFile(name)as zf:assert zf.testzip()is None
  kind='媒体回读';file='assets5.log + avtest6.log';res='SHA256 与 CRC 通过。'+av[k][0];why='保留解码证据，完整媒体质量或剪辑评价尚未验证。'
 elif k in pro:
  n,c,size=pro[k];file='pro6.log + project6/pinned6.json';kind='素材清单';res=f'锁定文件 {n}，按核验方式统计 {c}，清单字节 {size}。';why='元数据不等同完整下载，待补齐媒体和编辑器。'
 elif k in meas:
  m,*v=meas[k];file='measure6b.log';kind='组件核验'
  if m=='auth':
   file+=' + registry6.log';res=f'{v[0]}，题号匹配 {v[1]}，原仓库匿名访问 401。';why='待授权，保留原题，不替换资源。'
  elif m=='agg':
   res=f'{v[0]} 项，{v[1]} 组，全量、空、单项得分 {v[2:5]}，完整、缺失、重复检查 {v[5:]}。';why='原聚合可能让部分输入满分，保留完整性检查，逐项评审仍需模型。'
  elif m=='motion':res=f'参考哈希匹配 {v[1]}/{v[0]}。';why='待补 gt-trace.tar 并验证轨迹。'
  elif m=='camera':res=f'相机有效帧 {v[1]}/{v[0]}，有序 {v[2]}。';why='保留可读轨迹，仍需视频重建对照。'
  elif m=='creation':res=f'时长范围内镜头 {v[2]}/{v[0]}，权重和 {v[1]}。';why='保留脚本和权重，内容质量未判。'
  elif b=='KRA':
   res=f'输入 {v[1]}/{v[0]}。'+('参考、偏移 0.5%、2%、空值分别得分 '+str(v[2])if v[2]else'字符串近似分支需模型。');why='仅核验可离线执行的部分，未验证完整解答。'
  else:
   assert b=='SAB';res=f'参考、空白和截断图通过情况 {meas[k]}。';why='图像完整性通过，语义评价仍缺。'
 else:raise ValueError(k)
 r[7:11]=[state,kind,res,why];r[16]=file
for r in extra:
 k=r[4];b=k.split(':')[0]
 if k in cad:
  pos,neg,reverse,meta=cad[k];assert pos==1 and neg==0
  msg=f'实体自比 {pos}，平移负例 {neg}，逆序交并比 {reverse:.6f}，距元数据 {abs(reverse-meta):.6f}。';file='cad6.log'
 elif k in again:
  msg='重复异常对照通过，继续暂停。';file='repeat6.log'
  if b=='TP':msg+=trip(k);file+=' + cost6.log'
 elif k in fix:
  v=fix[k];file='recheck6.log'
  if b=='SP':assert v[0][0]>0;msg=f'补充数据库重测有 {v[0][0]} 行，须保留非空对照。'
  else:msg=f'重跑 {len(v)} 版，稳定区外对照 {sum(x[1]for x in v)} 版。'
 elif k in wt:
  a=[x[0]for x in wt[k][0]];assert a==[1,0,0,1];msg=f'重跑四组得分 {a}。仅 WPS。';file='wt6.jsonl + office6.log'
 elif b=='GD':
  n=len(D[k]['deliverable_files']or[]);msg=f'重核交付清单 {n} 件。'+('隔离包未打开。'if n else'缺参考。');file='rows.json'
 elif b=='MF':
  assert "declaration '"+k[3:]+"' uses sorry"in lean;msg='再次对照声明名，命中 uses sorry，拒绝仅凭退出码通过。';file='linux5/leanB.log'
 elif k in sw:
  assert sw[k]==[1,0];msg='复查已有双运行日志，退出码 1→0，未重跑。';file='linux5/pairB.log'
 elif k in we:
  _,_,diff,rep=we[k];file='office5/wepdf.jsonl + office6.log'
  if k=='WE:'+w:msg='重读 XML，确认 minorGridlines 变化，不能只用渲染差异。';file+=' + formats5.log'
  else:assert diff>rep;msg='复查既有 WPS 日志，文件间差异高于重复渲染差异，仍缺 Word。'
 else:raise ValueError(k)
 r[9]=msg+' '+r[9];r[16]=file
save('151题工程复验',header,[r for r in M if r[4]in eng])
save('655题项目复验',header,M);save('既有问题复验',header,extra)
allrows=old
def summary(rows,i=7):return '，'.join(k+' '+str(n)for k,n in Counter(r[i]for r in rows).items())
summ=[]
for r in S:
 m=[x for x in M if x[1]==r[1]];e=[x for x in extra if x[1]==r[1]]
 summ.append(r[:4]+[len(m),len(e),summary(m),summary(m,8),r[8],r[9],r[10],sum(x[4]in eng for x in m)])
save('68专项项目进度',['领域','编号','专项','原精选','本批','另查','本批结论','本批证据','前轮材料','补缺状态','专项目标','本批工程151'],summ)
save('1342题项目状态',header,allrows)
print(summary(M),summary(M,8),summary(old),len(eng&pair.keys()),sum(x[4]>0 for x in summ),sum(x[5]>0 for x in summ))
records=[[r[1],r[4],r[7],r[8],r[13],r[6]+' · '+r[5],r[9],('证据文件 '+r[16] if r[4]in L else '沿用前轮'),r[10],r[11]+'。'+r[12],r[14],r[15],'current'if r in M else 'extra'if r in extra else 'old']for r in allrows]
s=P('运行模板.html').read_text(encoding='utf-8-sig')
s=s[:s.index('<p>')]+'''<p>本轮 655 题，另查 147 道既有问题及对照题。可复判仅表示本机已有可复用的对照证据，尚未正式入库。</p><p>'''+summary(M)+'''。本轮未调用模型，Microsoft Office 未检出，WPS 仅作兼容验证。</p>
<a href="151题工程复验.csv">工程 151 题</a><a href="655题项目复验.csv">655 题明细</a><a href="既有问题复验.csv">既有问题复验</a><a href="68专项项目进度.csv">专项汇总</a><a href="1342题项目状态.csv">全量状态</a><a href="本轮验证.html">前轮结果</a>'''+s[s.index('<main>'):]
s=s[:s.index('const records=')]+'const records=A\n'+s[s.index('for(let v of new Set'):]
s=s.replace("code='all'","code='current'").replace('本轮遗留 · 1,180','本轮 · 655').replace('补缺材料 · 3,708','另查 · 147')
s=s[:s.index("$('banner').textContent")]+"""$('banner').textContent=s?s[0]+' / '+s[2]+'　精选 '+s[3]+'，本批 '+s[4]+'，另查 '+s[5]+'。'+s[6]+' '+s[10]:code=='new'?'既有问题及对照题单列，不占 655 题。':code=='current'?'仅显示本批 655 题，其中 151 道工程题。按专项查看时包含全部历史精选。':code=='13'?'原 13 题全部保留。':'全部精选，含沿用前轮的记录。'
let f=$('filter').value,q=$('query').value.toLowerCase(),L=records.filter(r=>(code=='all'?true:code=='current'?r[12]=='current':code=='13'?r[5].includes('原13题'):code=='new'?r[12]=='extra':code==r[0])"""+s[s.index('&&(!f||'):]
s=s.replace('</style>','article{overflow-wrap:anywhere}section{min-width:0}</style>')
s=s.replace('DATA_HERE',json.dumps([summ,records,[]],ensure_ascii=False).replace('<',r'\u003c'))
P('项目复验.html').write_text(s,encoding='utf8')
