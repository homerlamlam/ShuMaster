from audit3 import *
import html
A=json.loads(P('audit.json').read_bytes());B=json.loads(P('gapout.json').read_bytes())
S=tab('../第二轮精选/68专项总览.csv')
guard=defaultdict(list)
for i,n,t in map(json.loads,open('guard.log')):guard[i].append((n,t))
patches={k:(n,m)for k,n,m in map(json.loads,open('patches.log'))}
X={x[5]:x for x in R}
assert len(A)==len(X)==1342 and {x[4]for x in A}==set(X)
assert len(S)==68 and len(set(x[0]for x in S))==8 and len(B)==len(set(x[1]for x in B))==5680
assert {x[4]for x in A if x[5]=='原13题'}=={r[0]for r in tab('../选题实证/优先复测明细.csv')}
assert {x[0]for x in B}=={s[1]for s in S}-{x[1]for x in A}
def save(name,H,L):
 with open(name+'.csv','w',encoding='utf-8-sig',newline='')as f:
  w=csv.writer(f);w.writerow(H.split())
  for row in L:
   assert len(row)==len(H.split())
   w.writerow([("'"+v if v.lstrip().startswith(('=','+','-','@')) else v)if isinstance(v,str)else v for v in row])
def norm(t):return t.replace('True','是').replace('False','否')
for r in A:
 key=r[4];k,i=key.split(':',1);assert r[:4]==X[key][:4] and all(r[8:13])
 if k=='SS':
  g=guard[i];assert len(g)==len(sheet[i])
  r[10]+=f'。本地附检接受目标并识别额外写入 {len(g)} 例，检出原有内容改动 {sum(t for _,t in g)} 例'
  r[11]+='。附检只比对原簿和参考一致的区外缓存值，独立告警，不改原分'
 if k=='SB':
  scores=[]
  for mode in ['off','on']:
   f=P('../../ShuMaster/runs/web-20261220-083741-534802/verify')/mode/'checks'/i/'score.json'
   if f.is_file():
    j=json.loads(f.read_bytes());scores.append(str(j['passed'])+'/'+str(j['tests']))
  if len(scores)==2:r[10]+='。历史关、开用例通过数 '+'、'.join(scores)+'（旧版记录，本轮未重跑）'
 if k in ['SW','MS']:
  a,b=patches[key];assert a and b;r[10]+=f'。Git 解析修复 {a} 文件、测试 {b} 文件，未应用补丁'
 if k=='TAT' and D[key]['scale']=='percent' and D[key]['derivation'].strip()=='2,010/442,262':
  val=2010/442262*100;assert round(val,2)==float(D[key]['answer'])
  r[10]=f'按占比换算 2,010 ÷ 442,262 × 100 = {val:.6f}%，两位小数与参考一致。入口语法通过';r[6]='保留可复核'
 if k=='GD'and '缺失'in r[11]:r[6]='暂缓验收';r[11]='交付压缩包未通过本地完整性或大小检查，隔离保留索引，不进入试测'
 for n in [8,9,10]:r[n]=norm(r[n])
 r+=[X[key][6],X[key][15],X[key][24]]
for r in B:
 r[4]=norm(r[4]);r.extend([digest(path(s))for s in r[7:9]])
save('精选逐题验收','领域 编号 专项 类型 题号 上轮 去向 证据层级 素材 参考 判分与反例 保留限制或暂缓原因 选题理由 作用 题目 题源 判分线索 原文件SHA256 判分文件SHA256 来源 使用边界 后续验收',A)
save('七项补缺逐条核对','专项 题号 内容 选择理由 实测或核对 去向 限制与原因 来源 依据或同文件 文件SHA256 依据SHA256',B)
L=[]
for r in A:
 for u in Ex.get(r[4],[]):
  L.append([r[4],u,'通过基础读取'if checkfile(u)else'待核',digest(path(u))if path(u).exists()else''])
save('辅助文件清单','题号 原文件 基础检查 SHA256',L)
summary=[];tasks=[]
for s in S:
 dom,num,name=s[:3];a=[r for r in A if r[1]==num];b=[r for r in B if r[0]==num]
 n=Counter(r[7]for r in a);m=Counter(r[5]for r in b)
 direction={'SCI-09':'补到日序列，需独立切分输入、对齐官方误差','SEC-01':'补到真实时间窗，需校准重复报警与时间权重','SEC-02':'仅依赖名诊断，仍缺版本关系与公告映射','SEC-03':'仅合成标注诊断，仍缺独立脱敏交付判分器','IND-08':'已有可行排程和约束校验，需冻结资源与目标基线','FIN-07':'中文检索诊断，仍缺可直接计分的财报原题','FIN-08':'原胜差题待归类，另列财报差额备选，不合并计数'}.get(num,s[14])
 summary.append([dom,num,name,len(a),sum(r[5]=='原13题'for r in a),n['原判分核心实跑'],n['本地实跑'],n['静态核对'],len(b),'、'.join(f'{k} {v}'for k,v in m.items()),direction,s[12]])
 for source in sorted(set(r[19]for r in a)):
  g=[r for r in a if r[19]==source];tasks.append([num,name,source,len(g),'、'.join(sorted(set(r[7]for r in g))),' / '.join(dict.fromkeys(r[21]for r in g))[:420],' '.join(r[4]for r in g)])
 for source in sorted({r[1].split(':')[0]for r in b}):
  g=[r for r in b if r[1].startswith(source+':')];tasks.append([num,name,source,len(g),'新增材料',direction,'见七项补缺逐条核对'])
save('68专项进度','领域 编号 专项 已选 原13 原判分核心 本地专项实跑 静态核对 新材料条数 新材料去向 后续验证 上轮缺口',summary)
save('适配队列','编号 专项 题库 记录数 核验范围 下一步 关联题号',tasks)
print(Counter(r[6]for r in A),len(tasks),len(L),Counter(x[2]for x in L))
print(Counter(r[7]for r in A),sum('历史关'in r[10]for r in A))
data=[summary,[r[:17]+[r[19]]for r in A], [r[:9]for r in B]]
P('专项验收.html').write_text(P('界面.html').read_text(encoding='utf-8-sig').replace('DATA_HERE',json.dumps(data,ensure_ascii=False).replace('<','\\u003c')),encoding='utf8')
