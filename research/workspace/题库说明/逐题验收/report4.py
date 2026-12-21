from grab import *
from collections import Counter,defaultdict
def lines(f):
 return [json.loads(l)for l in P(f).read_text(encoding='utf-8-sig').splitlines()if l.startswith('["')]
def save(f,h,rows):
 with open(f+'.csv','w',encoding='utf-8-sig',newline='')as out:
  w=csv.writer(out);w.writerow(h.split())
  for a in rows:
   assert len(a)==len(h.split()),(f,len(a))
   w.writerow(["'"+v if isinstance(v,str)and v.strip().startswith(('=','+','-','@'))else v for v in a])
a=tab('精选逐题验收.csv');old=tab('七项补缺逐条核对.csv')
s=tab('68专项进度.csv')
g=json.loads(P('gap4.json').read_bytes())
gext=[r[:9]for r in old if r[0]in ('IND-08','SCI-09','SEC-01')]
wanted={x[4]for x in a if x[7]=='静态核对'}
out={};evidence={}
def keep(k,kind,result,note,ok,file):
 if k not in wanted:return
 assert kind!='异常'and k not in out,k
 out[k]=[kind,result,note,ok];evidence[k]=file
for f in ['office4.log','misc4.log','other4.log']:
 for row in lines(f):keep(*row,f)
for k,kind,result,note,ok in lines('ppt4b.log'):
 out[k]=[kind,result,note,ok];evidence[k]='ppt4b.log'
for k,kind,result,note,ok in lines('fix4.log'):
 if k in out:
  out[k]=[kind,result,note,ok];evidence[k]+=' + fix4.log'
for k,j,n,status,msg in lines('engineering.log'):
 mode,f,b,pos,neg,reg=j
 ok=pos=='FULL' and neg=='NO'and reg=='NO'and status=='双补丁及还原通过'
 keep(k,'工程补丁与判分核心',f'按提交取 {n} 个基线文件，{status}。{mode}，转绿 {f}、回归 {b}。参考、未修复、回归失败分别为 {pos}、{neg}、{reg}。'+msg,('缺回归项。'if not b else '')+'仅复现报告判定与文件变化，未构建完整仓库或运行回归测试。',ok,'engineering.log')
for k,tests in lines('wt4.jsonl'):
 pos,orig,blank=[v[0]for v in tests]
 keep(k,'原工作簿判分',f'原 compute_reward 评分，参考 {pos}、原样 {orig}、空簿 {blank}。实际模式 {tests[0][1]}，权重 {tests[0][2]}','按生效的单元格和结构权重判定，未覆盖公式等价与所有区外破坏。',[pos,orig,blank]==[1,0,0],'wt4.jsonl')
ev={k:(v,f)for f in ['ev4b.log','ev271.log','ev630.log']for k,v in lines(f)}
for k,(v,f)in ev.items():
 ok=v[0][0]=='PASS\n' and not v[0][2]and v[1][2]=='1'
 keep(k,'隔离函数测试',f'WASI 参考解 {"通过"if not v[0][2]else "异常"}，返回 None 的反例触发 {v[1][1].splitlines()[-1].split(":")[0]}。'+('提高指令预算后复跑。'if k.endswith('/271')else ''),'未挂载本机目录，不继承网络。数值近似比较采用兼容实现，未运行完整 EvalPlus 服务。',ok,f)
sb=defaultdict(dict)
for f in ['sb4.log','video4.log']:
 for k,arm,n,m,ok in lines(f):sb[k][arm]=(n,m,ok)
assert len(sb)==26 and all(len(d)==2 for d in sb.values()),len(sb)
for k,d in sb.items():
 off,on=d['off'],d['on'];same=all(v[2]is True for v in d.values())
 out[k]=['旧交付复判',f'原评分器复跑关闭 {off[0]}/{off[1]}，开启 {on[0]}/{on[1]}，历史得分及判分文件指纹均相符 {same}','只复判既有产物，未重新作答，不能据此推断增益稳定。',same]
 evidence[k]='video4.log'if k=='SB:video-silence-remover'else 'sb4.log'
assert len(wanted)==1180 and set(out)==wanted,(len(out),wanted-set(out))
def clean(t):return t.replace('True','是').replace('False','否').replace('None','不适用') if '返回 None'not in t else t
guards={l.split()[0]for l in open('guard4.log')if l.strip().endswith(' ok')};assert len(guards)==29
table=[];ui=[];decisions={}
for r in a:
 k=r[4];src=k.split(':')[0];q=r[:17]+[r[19]]
 if k not in out:
  q[7]='上轮·'+r[7]
  if src=='TAT':
   new=next(x for x in lines('misc4.log')if x[0]==k);q[10]+='。本轮补核 '+new[2]
  ui.append(q);continue
 kind,test,note,ok=out[k]
 if not ok:state='保留待适配'
 else:state='保留待复核'
 if kind in ['会话预检','资源预检','依赖预检','证明预检','评分规则读取','环境装载','历史复算','交付约束','图像对照','数值参考读取','文件对照','输入适配','结构参考核对']:state='保留待适配'
 if kind=='演示交付试跑':state='保留待适配'
 if src=='GD'and not ok:state='暂缓验收';note=('未提供独立参考交付物，不能只凭量表计分。'if '参考可读 0/0'in test else '交付压缩包未通过本地检查。')+note
 if src=='WB'and not ok:state='暂停单独计分';note='目标副作用清单为空，空答也会匹配。需对最终答复另设可核依据。'
 if src=='TP':
  if not ok:state='暂停单独计分';note='小写冲突漏判，增加大小写归一检查后仍须核完整行程。'
  else:state='保留待适配'
 if src in ('SW','MS')and not ok:state='保留需补判'
 if src=='AV'and kind=='原指标探针':state='保留待适配'
 if src=='KRA'and not ok:state='保留待适配'
 if src=='AD'and not ok:state='保留待适配'
 if kind in ('旧交付复判','隔离函数测试','原工作簿判分')and ok:state='保留可复判'
 if src=='WB'and ok:note='该分支只核有副作用的动作集合，忽略操作顺序。需验证最终状态和答复。'
 if k in guards:
  test+='。'+('附检已拒绝三种变体，接受非冲突输入，拒绝缺日'if src=='TP'else '附检已将空动作与多余动作分别转入复核')
  note=note.replace('增加大小写归一检查后','本地附检归一后')
  evidence[k]+=' + guard4.log'
 q[6:8]=[state,kind];q[10]=clean(test);q[11]=note
 table.append([*r[:6],r[19],state,kind,clean(test),note,r[12],r[13],r[14],r[15],r[16],evidence[k],r[17],r[18]])
 ui.append(q);decisions[k]=state
save('1180题运行记录','领域 编号 专项 类型 题号 原分组 题库 结论 证据类型 本轮结果 保留限制或暂缓原因 上轮理由 作用 摘要 原题 判分 文件记录 原件指纹 判分指纹',table)
save('四项主任务核对','专项 原题号 内容 选择理由 核验结果 结论 限制与原因 题源 参照',g)
summary=[];cards=[];todo=[]
for d in s:
 dom,num,name=d[:3];L=[r for r in table if r[1]==num];M=[r for r in g if r[0]==num];G=[r for r in g+gext if r[0]==num]
 c=Counter(r[7]for r in L);n=Counter(r[5]for r in M)
 def fmt(c):return '，'.join(str(x)+' '+str(i)for x,i in c.items())
 current=fmt(c)or'本轮无遗留题'
 summary.append([dom,num,name,d[3],len(L),d[4],current,fmt(Counter(r[8]for r in L)),len(M),fmt(n),d[10] if not M else '见四项主任务核对'])
 cards.append([dom,num,name,d[3],d[4],0,0,0,len(G),fmt(Counter(r[5]for r in G)),current])
 for src in sorted(set(r[6]for r in L)):
  group=[r for r in L if r[6]==src]
  todo.append([num,name,src,len(group),fmt(Counter(r[7]for r in group)),' / '.join(dict.fromkeys(t[10]for t in group)), ' '.join(r[4]for r in group)])
save('68专项运行进度','领域 编号 专项 原精选 本轮遗留 原13 去向 证据类型 新增材料 新增去向 后续',summary)
save('运行适配队列','编号 专项 来源 题量 去向 仍需验证 题号',todo)
print(Counter(r[7]for r in table));print(Counter(r[8]for r in table))
print('SB',sum(t[1]for d in sb.values()for t in d.values()),sum(all(t[-1] is True for t in d.values())for d in sb.values()))
print('G',len(g),len(gext))
assert len(g)==3561 and len(gext)==147 and len(s)==68
payload=json.dumps([cards,ui,g+gext],ensure_ascii=False).replace('<','\\u003c')
P('运行验证.html').write_text(P('运行模板.html').read_text(encoding='utf-8-sig').replace('DATA_HERE',payload),encoding='utf8')
