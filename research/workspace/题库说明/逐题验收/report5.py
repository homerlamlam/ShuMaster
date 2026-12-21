from grab import *
from collections import Counter,defaultdict
def read(f,p=''):
 return [json.loads(l[len(p):])for l in P(f).read_text(encoding='utf-8-sig').splitlines()if l.startswith(p or '[')]
def idx(f,p=''):return {k:v for k,*v in read(f,p)}
A=tab('1180题运行记录.csv');old=tab('精选逐题验收.csv');S=tab('68专项运行进度.csv')
co=idx('linux5/collection.log','RESULT ');runs=defaultdict(dict);sol={}
for g in 'BCDEFGH':
 f='linux5/real'+g+'.log'
 if not P(f).exists():continue
 for k,mode,rc,n,v,msg in read(f,'RESULT '):
  if mode=='collect':co[k]=[rc,n,msg]
  else:runs[k][mode]=rc,n,v,msg,g
 for k,rc,e in read(f,'SOLVE '):sol[k]=rc,e
sk=idx('sk5b.log');files=idx('formats5.log');word=idx('office5/wepdf.jsonl')
ppt={**idx('office5/pp.jsonl'),**idx('office5/ppfix.jsonl')}
office={(x[0],x[1]):x[2:]for f in ['docx','xlsx','pptx','review']for x in read('office5/'+f+'.jsonl')}
media=idx('linux5/media.log','MEDIA ')
if P('linux5/retryMedia.log').exists():media.update(idx('linux5/retryMedia.log','MEDIA '))
assets=idx('avtest5.log')
nums=idx('numerical5.log');ctrl=idx('controls5.log');science=idx('sabfinal5.log')
lean=P('linux5/leanB.log').read_text();assert 'CHECK 0'in lean and 'error:' not in lean
assert lean.count('uses sorry')==19
def assess(r):
 k=r[4];s,i=k.split(':',1)
 wait='保留待适配';check='保留待复核';hold='暂停单独计分';good='保留可复判'
 if k in co:
  rc,n,msg=co[k]
  if 'oracle'in runs[k]:
   x=runs[k]['untouched'];rc,n,v,e,g=runs[k]['oracle'];b=sol[k]
   time='墙钟与虚拟时钟均触发原脚本限时。'if g=='G'else ''
   result=f'Linux 组 {g}，未交付通过 {x[2]}/{x[1]}，解法退出码 {b[0]}，参考通过 {v}/{n}。'+time
   if rc==0 and n==v and x[0]==1 and x[1]==n and not b[0]:
    note={'TB:raman-fitting':'安装命令未找到 pip，预置 SciPy 后原断言全部通过。','TB:log-summary-date-ranges':'预装命令行依赖并延长解法外层时限。','SB:adaptive-cruise-control':'映射 /root 路径并延长外层时限。','SB:r2r-mpc-control':'映射 /root 路径。','TB:cancel-async-tasks':'虚拟时间无法证明实际墙钟达标。'}.get(k,'')
    return (check if time else good),'工程对照',result,note+'原测试能区分空工作区与参考产物。仅限本地环境，未验证官方整镜像与模型表现。'
   return wait,'工程对照未通过',result+(e or b[1][-110:]),('断网缺外部价格表。'if 'reserves-at' in k else '')+'保留原题排查运行偏差，参考未全过时不得归因于答题者。'
  prefix=''
  if s=='SK':
   url,h,count,m,reason=sk[k]
   prefix=(f'指定提交 {h[:10]}，文件 {count}，常见构建清单 {m}。'if count else reason+'。')
  return wait,'测试发现'if rc==0 and n else '入口受阻',prefix+(f'Linux 收集 {n} 项测试。'if rc==0 and n else f'Linux 收集退出 {rc}，{msg.strip() or "需补依赖"}'),('未重建指定项目与运行时。'if s=='SK'else '仍需完整夹具或依赖。')+'有上游测试可追溯，未执行完整作答与判分。'
 if s=='WE':
  a,b,c,d=word[k];special=k in files
  return check,'文档对照',f'WPS 输入 {a} 页，参考 {b} 页，渲染差异率 {c:.6%}，两次参考差异 {d:.6%}。'+('图表首个数值轴 minorGridlines 从无到有，补查 XML 可分辨。'if special else ''),'保留已验证的参考差异。WPS 与 Microsoft Word 须分列，像素差无法证明内容正确。'
 if s in ('WS','GD'):
  f=files[k][0];n=sum(ok for _,ok,_ in f);pages=sum(v for t,ok,v in f if t=='.pdf'and ok)
  w=[(j,x)for (i,j),x in office.items() if i==k]
  no=[j for j,x in w if x[0]!='ok']
  parts='，'.join(f'{t}×{m}'for t,m in Counter(x[0]for x in f).items())
  return wait,'文件实读',f'{parts or "无独立附件"}。格式或基础读取 {n}/{len(f)}，PDF 渲染 {pages} 页，WPS 打开 {len(w)-len(no)}/{len(w)}。'+('未打开 '+','.join(no)if no else ''),('需独立盲评参考交付与量表。'if s=='GD'else '缺独立标准成品，须核内容和交付要求。')+'保留实际任务，文件可读不等于完成。旧格式只查文件头，普通文本仅验字节。'
 if s=='PP':
  if k not in ppt:return wait,'缺原模板',r[9],'原编辑步骤可追溯，未定位对应模板，禁止空白替代。'
  v=ppt[k][0]
  return wait,'演示文件实开',f'WPS 重开 {v["slides"]} 页、{v["shapes"]} 个对象。'+r[9],'可复用交付链，须核真实图片、版式与任务内容。'
 if s=='SCI':
  m,a,b,d=nums[k]
  return wait,'数值对照',f'HDF5 中 {m} 个数据集，无 pickle 往返一致 {a} 个，单值扰动被拒 {b} 个，含非有限值 {d} 个。','保留可追溯测试数据。局部数组比较未覆盖整段程序，镜像来源与官方容差仍需复核。'
 if s=='CM':
  w,h,d,m,b=nums[k]
  return wait,'图像对照',f'目标预览 {w}×{h}，输入差异 {d} 像素，纵移五行差异 {m}，白图差异 {b}。','保留绘图修改任务，预览图可查空白与错位，无法代替图表语义判分。'
 if s=='MF':
  miss="'"+i+"' uses sorry"in lean
  return (hold if miss else check),'Lean 内核',('上游声明使用 sorry，编译退出 0 仍不通过证明验收。'if miss else '原证明在 Lean 3.42.1 与锁定 mathlib 中通过，无占位警告。'),('保留命题，禁用占位证明作为正例。'if miss else '保留可核证明。需进一步限制提交可引入的公理并核对命题。')
 if s in ('FV','AV'):
  if k in assets:
   value,h=assets[k];assert value!='ERR'
   return wait,'媒体实读',f'素材完整性校验通过，包摘要 {h[:12]}。'+value,'保留锁定素材。未跑整段修复与全部质量指标，不调用模型。'
  if s=='AV'and any(v in k for v in ('agentic-vbench-assembly-','agentic-vbench-sequencing-')):
   a,b=media[k]
   return wait,'素材待授权',f'原判分与解法脚本 bash 语法退出 {a[0]}/{b[0]}。来源数据集匿名元数据请求 HTTP 401。','保留指定素材索引，匿名不可用不代表素材不存在。未用其他视频替代。'
  if k not in media:return wait,'待核入口',r[9],r[10]
  a,b,*out=media[k]
  if len(out)==3:
   x,y,z=out
   def val(v):return v[2]if len(v)>2 else '无分 '+v[1][-75:]
   ok=x[0]==y[0]==z[0]==0 and val(x)==0 and val(z)==1
   return (good if ok else wait),'视频答案对照',f'原脚本空交 {val(x)}，解法退出 {y[0]}，参考 {val(z)}。'+('显式指定 SOLUTION_PATH。'if 'minecraft'in k else ''),('保留能分辨参考与空答的原判分器。'if ok else '参考对照未达标，需查脚本或附件。')+'未核实原视频播放与授权，不代表完成观看作答。'
  return wait,'媒体入口',f'Linux bash 语法检查，判分入口退出 {a[0]}，解法入口退出 {b[0]}。'+(f'空目录验证器退出 {out[0][0]}，{out[0][1][-85:]}'if out else ''),'保留上游任务。'+r[10]
 if s=='SAB':
  n,h,ph,*v=science[k];base=f'官方包数据目录 {n} 文件，原程序 {ph[:10]}，判分 {h[:10]}。'
  if i=='45':return check,'原判分补查',base+'参考 12/12，空答 0/12，额外人员仍得满分，补查表头与人员集合后拒绝。','保留原分与补查结果，启用前复核额外行政策。'
  if i=='72':return check,'数值对照',base+f'按原预处理用 NumPy float32 代替 Torch 转换，正反相关 {v[0]} / {v[1]}，阈值 0.73。','保留相关性判分。未跑训练及完整原 Torch 环境。'
  return wait,'模型裁判暂停',base+f'解码参考图 {v[-1]}。','保留原资料，原脚本依赖视觉模型，未调用。'
 if s=='KRA':
  ms,values=ctrl[k]
  return (check if values else wait),('原指标对照'if values else '模型裁判暂停'),'官方指标 '+','.join(ms)+'。'+' '.join(f'{m} 参考 {a:.6g} 错答 {b:.6g}'for m,a,b in values),('已复现指标，仍需核齐数据和查询。'if values else '原指标依赖模型，保留待授权测试。')+r[9].split('，')[0]
 if s=='AD':
  n,a,b,c,d=ctrl[k]
  return wait,'调用序列对照',f'读取 {n} 个调用和参数表达式，参考序列匹配，删首步与重复首步被拒。','保留原动作链。仅比较语法结构，未执行工具与状态回放，等价路径不能据此判错。'
 if s=='TP':
  a,b,c,*v=ctrl[k]
  return wait,'行程约束',f'官方参考库 {a} 项，题表 {b} 项，按标题命中 {c} 项。日期和预算边界通过，缺日与超支被拒。','保留约束题，尚需按真实价格计算完整行程，不以总额探针代替计费。'
 raise ValueError(k)

header='领域 编号 专项 类型 题号 原分组 题库 结论 证据类型 本轮结果 保留限制或暂缓原因 选题依据 作用 摘要 原题 判分 文件记录 原件指纹 判分指纹'.split()
def save(name,head,L):
 with open(name+'.csv','w',newline='',encoding='utf-8-sig')as f:
  w=csv.writer(f);w.writerow(head)
  for row in L:
   assert len(row)==len(head)
   w.writerow([("'"+x if isinstance(x,str)and x.startswith(('=','+','-','@'))else x)for x in row])
M=[r[:7]+list(assess(r))+r[11:]for r in A if r[7]=='保留待适配']
fix=read('fix5.log');extra=[];wt=idx('wt5.jsonl')
repeat=set(l.split()[0]for l in P('repeat5.log').read_text().splitlines()if l.endswith(' ok'))
D=json.loads(P('rows.json').read_bytes());E=json.loads(P('extras.json').read_bytes())
for r in A:
 k=r[4];s=k.split(':')[0]
 if r[7]=='暂停单独计分':
  assert k in repeat
  out=('暂停单独计分','规则回归','交通限制大小写及分隔符变体、空交与允许项回归通过。'if s=='TP'else '空动作与多余动作已分流至答复或副作用复核。','继续保留原题。未核完整行程或最终答复，不单靠该项得分。')
 elif r[7]=='暂缓验收':
  refs=D[k]['deliverable_files']or []
  if refs:
   b=path(E[k][-1]).stat().st_size
   out=('暂缓验收','附件隔离',f'交付索引 {len(refs)} 个，本地缓存 {b} 字节。','压缩附件完整性未确认，保留索引，不运行。')
  else:out=('暂缓验收','缺成品','再次核对原记录，独立参考交付清单为空。'+r[9],'保留量表和题面，补齐参考成品前不单独计分。')
 elif r[7]=='保留需补判':
  assert s=='SW'
  out=('保留可复判','补充回归','Django 修复前 18 项有 4 个错误，修复后 18 项全过。'if 'django'in k else 'Sphinx 修复前 3 项有 1 个失败，修复后 3 项全过。','原回归清单为空，补用同提交的项目测试。补测单列，未更改官方分。')
 elif s=='WT':
  scores=[v[0]for v in wt[k][0]];assert scores==[1,0,0,1]
  out=('保留可复判','工作簿重算','原判分器对参考、原样、空簿、WPS 重算另存分别为 1、0、0、1。','保留可分辨交付，仍需 Microsoft Excel 同版本复核。')
 else:continue
 extra.append(r[:7]+list(out)+r[11:])
for r in old:
 if r[6]!='保留需补判':continue
 k=r[4];rows=[x for x in fix if x[0]==k];assert rows
 if k.startswith('SS:'):
  n=sum(x[2]for x in rows);res=f'{len(rows)} 个版本的参考均通过，额外工作表均被拒。{n} 版在目标区外找到稳定单元格并拦截公式改写。'
  why='原 13 题保留。未找到稳定单元格的版本不外推，未覆盖所有格式变更。'
 else:
  assert rows[0][1]>0
  res=f'原结果为空，内存副本补测 {rows[0][1]} 行，固定空答可被区分。'+rows[0][2]
  why='保留原查询与独立诊断，副本不覆盖原库或官方得分。'
 extra.append(r[:6]+[r[19],'保留需补判','边界补查',res,why]+r[12:17]+['fix5.log']+r[17:19])
def evidence(r):
 k=r[4];s=k.split(':')[0]
 if k in runs and 'oracle' in runs[k]:return 'linux5/real'+runs[k]['oracle'][-1]+'.log'
 if k in co:return 'linux5/collection.log + linux5/realB.log + linux5/realC.log + linux5/realF.log'+(' + sk5b.log'if s=='SK'else '')
 if k in assets:return 'assets5.log + avtest5.log'
 if k in media:return 'linux5/media.log + linux5/retryMedia.log + avindex5.log'
 if s in ['GD','WS']:return 'formats5.log + office5/docx.jsonl + office5/pptx.jsonl + office5/xlsx.jsonl + office5/review.jsonl'if r[7]!='暂缓验收'else 'rows.json'
 return {'WE':'office5/wepdf.jsonl + formats5.log','PP':'office5/pp.jsonl + office5/ppfix.jsonl + officePP5.log','SCI':'numerical5.log','CM':'numerical5.log','MF':'linux5/leanB.log + linux5/selectedB.lean','SAB':'sabfinal5.log','TP':'repeat5.log'if r[7]=='暂停单独计分'else 'controls5.log','WB':'repeat5.log','AD':'controls5.log','KRA':'controls5.log','SS':'fix5.log','SP':'fix5.log','WT':'wt5.jsonl','SW':'linux5/pairB.log'}[s]
for r in M+extra:
 k=r[4]
 for (key,field),(flag,detail) in office.items():
  if key!=k:continue
  if flag!='ok':r[9]+=f' {field} 隔离原因为{detail}。'
  elif detail.get('removed_template')or detail.get('embedded'):
   r[9]+=f' {field} 副本核查内嵌表 {detail["embedded"]} 个，剥离外部模板 {detail["removed_template"]} 个。'
 if r[8]=='缺原模板':
  u=next(x[13]for x in R if x[5]==k)
  r[9]+='。指定底稿 '+json.loads(path(u).read_text().splitlines()[0])['Base File']
 if k in runs and 'oracle'in runs[k]:
  if sol[k][0]!=0:r[9]+=' 参考执行异常 '+sol[k][1][-135:]
 if r[8]=='视频答案对照'and 'openttgames' in k:r[9]+='外层超时从 45 秒延长至 210 秒。'
 r[16]=evidence(r)
 assert all(P(p).is_file()for p in r[16].split(' + '))
save('748题逐题复验',header,M);save('判分问题复核',header,extra)
L={r[4]:r for r in M+extra};g={r[4]:r for r in A}
def original(r):
 if r[4]in g:return g[r[4]]
 return r[:6]+[r[19],r[6],r[7],r[8]+'。'+r[9]+'。'+r[10],r[11]]+r[12:17]+['精选逐题验收.csv']+r[17:19]
allrows=[L.get(r[4],original(r))for r in old]
def summary(rows,i=7):return '，'.join(k+' '+str(n)for k,n in Counter(r[i]for r in rows).items())
summ=[]
for r in S:
 m=[x for x in M if x[1]==r[1]];e=[x for x in extra if x[1]==r[1]]
 summ.append(r[:4]+[len(m),len(e),summary(m),summary(m,8),r[8],r[9],r[10]])
save('68专项逐题复验',['领域','编号','专项','原精选','本批','另查问题与工作簿','本批结论','本批证据','上轮新增材料','上轮补缺状态','专项目标'],summ)
save('1342题最新状态',header,allrows)
records=[[r[1],r[4],r[7],r[8],r[13],r[6]+' · '+r[5],r[9],('证据文件 '+r[16] if r[4]in L else '沿用前轮'),r[10],r[11]+'。'+r[12],r[14],r[15],'current'if r in M else 'extra'if r in extra else 'old']for r in allrows]
s=P('运行模板.html').read_text(encoding='utf-8-sig')
s=s[:s.index('<p>')]+'''<p>本轮 748 题，另查 63 道既有问题和 8 道工作簿。可复判仅表示本机已有可复用的对照证据，尚未正式入库。</p><p>'''+summary(M)+'''。本轮未调用模型，办公环境为 WPS。</p>
<a href="748题逐题复验.csv">748 题明细</a><a href="判分问题复核.csv">问题与工作簿</a><a href="68专项逐题复验.csv">专项汇总</a><a href="1342题最新状态.csv">全量状态</a><a href="运行验证.html">前轮及补缺</a>'''+s[s.index('<main>'):]
s=s[:s.index('const records=')]+'const records=A\n'+s[s.index('for(let v of new Set'):]
s=s.replace("code='all'","code='current'").replace('本轮遗留 · 1,180','本轮 · 748').replace('补缺材料 · 3,708','问题与工作簿 · 71')
s=s[:s.index("$('banner').textContent")]+"""$('banner').textContent=s?s[0]+' / '+s[2]+'　精选 '+s[3]+'，本批 '+s[4]+'，另查 '+s[5]+'。'+s[6]+' '+s[10]:code=='new'?'既有问题与重算验证单列，不占 748 题。':code=='current'?'仅显示本批 748 题。按专项查看时包含全部历史精选。':code=='13'?'原 13 题全部保留。':'全部精选，含沿用前轮的记录。'
let f=$('filter').value,q=$('query').value.toLowerCase(),L=records.filter(r=>(code=='all'?true:code=='current'?r[12]=='current':code=='13'?r[5].includes('原13题'):code=='new'?r[12]=='extra':code==r[0])"""+s[s.index('&&(!f||'):]
s=s.replace('</style>','article{overflow-wrap:anywhere}section{min-width:0}</style>')
s=s.replace('DATA_HERE',json.dumps([summ,records,[]],ensure_ascii=False).replace('<',r'\u003c'))
P('本轮验证.html').write_text(s,encoding='utf8')
print(summary(M),summary(M,8),summary(extra),len(media),len(office))
