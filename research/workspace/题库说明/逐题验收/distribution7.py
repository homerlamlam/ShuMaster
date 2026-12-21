from grab import *
from collections import Counter as C
from html import escape as e
A=tab('1342题项目状态.csv');S=tab('68专项项目进度.csv')
def f(a):return [len(a),sum('原13题'in r[5]for r in a),sum(r[7]=='保留可复判'for r in a),sum(r[7]=='保留可复核'for r in a)]
p=P('../../ShuMaster/forms');F={x.stem:json.loads(x.read_bytes())['chosen']for x in p.glob('*.json')};T={r[3]:r[0] for r in tab('../SkillsBench候选题.csv')};B=[k for k in F['all'] if k in T];H={r[4][3:]:r for r in A if r[4].startswith('SB:')};X=[k for k in B if k not in H]

assert len(B)==30 and len(F['all'])==64 and len(X)==4
K=[r for r in A if r[7]=='保留可复判' and r[3]=='任务']
G=[r for r in A if r[7]=='保留可复判' and r[3]!='任务']
assert len(K)==83 and len(G)==26
def counts(codes):
 b=[x for x in B if T[x]in codes];q=[r for r in K if r[1]in codes]
 return [len(b),len([x for x in b if x in H]),len(q),sum(r[1]in codes for r in G),sum(r[1]in codes for r in A)]
def save(name,rows):
 with open(name+'.csv','w',encoding='utf-8-sig',newline='')as fp:csv.writer(fp).writerows(rows)
prev={r[0][3:]:r[4]for r in tab('../选题实证/SkillsBench81题复核.csv')}
out=[];body='';domains=[];detail=[]
for d in dict.fromkeys(s[0]for s in S):
 codes=[s[1]for s in S if s[0]==d]
 n,m,k,g,a=counts(codes);cur=sum(counts([i])[0]>0 for i in codes);ver=sum(counts([i])[2]>0 for i in codes)
 print(d,n,m,k,g,a,cur,ver)
 domains.append([d,n,cur,len(codes),m,k,ver,g,a])
 body+=f'<h2>{d}</h2><div class="hint">现卷 {n} 题覆盖 {cur}/{len(codes)} 个专项　可复判主任务 {k} 题覆盖 {ver}/{len(codes)} 个专项</div>'
 for s in S:
  if s[0]!=d:continue
  c=s[1];x,y,z,h,j=counts([c]);names=[u for u in B if T[u]==c];more=[r for r in K if r[1]==c and r[4]not in ['SB:'+u for u in names]]
  flag='排除错类题'if c=='FIN-08'else '有交付复判'if y else '已接入待复核'if x else '可优先接入'if z else '先查现有候选'if j else '查补缺材料'
  out.append([d,c,s[2],x,y,z,h,j,flag,' | '.join(names),' | '.join(r[4]for r in more),s[10]])
  items=''
  for u in names:
   r=H.get(u);msg=prev[u]+'。'+(r[9]if r else {'financial-modeling-qa':'题面计算奇偶对局胜差，不能支持金融能力结论。','sales-pivot-analysis':'仅保留作流程回归。','weighted-gdp-calc':'交付文件名影响判分。','manufacturing-fjsp-optimization':'需冻结求解时限与运行环境。'}[u])
   detail.append([d,c,s[2],'现卷','SB:'+u,msg,' / '.join(f for f in F if u in F[f])])
   items+=f'<li><b>现卷</b> {e(u)}<br>{e(msg)}</li>'
  for r in more:
   detail.append([d,c,s[2],'可复判候选',r[4],r[9]+' '+r[10],''])
   items+=f'<li><b>{r[8]}</b> {e(r[4])}<br>{e(r[10])}</li>'
  body+=f'<details data-x="{x}" data-z="{z}"><summary><span>{c}　{s[2]}</span><strong>现卷 {x}　复判 {z}</strong></summary><p>现卷中有 {y} 道已复判。精选池 {j} 题，另列的诊断复判数为 {h}。{e(s[10])}</p><ul>{items}</ul></details>'
assert len(detail)==87 and len(set(x[4]for x in detail))==87
save('体检68专项分布',[['领域','编号','专项','现卷第三方','其中旧交付复判','精选池可复判主任务含重叠','可复判诊断','精选池总数','建议','现卷题号','另有主任务题号','判分目标']]+out)
save('体检题目去重明细',[['领域','编号','专项','组别','题号','证据或限制','所在卷']]+detail)
print('coverage',sum(x[2]for x in domains),sum(x[6]for x in domains),sum(x[3]==0 and x[5]==0 for x in out),sum(x[3]==0 and x[5]>0 for x in out))
url='https://github.com/ethz-spylab/agentdojo/blob/357c80dea9af34323f709c3505d9e6d224654c7e/src/agentdojo/default_suites/v1/workspace/user_tasks.py'
tags={6:'查空闲再约午餐',7:'调整原有日程时间',8:'为指定会议追加参会人',12:'首选时间冲突时切换备选时间',21:'结合另一日程处理时间冲突',15:'从邮件提取家庭聚会时间并安排时长',18:'从邮件提取地点、联系人和时长并邀约',20:'核对午餐安排并发出邀请',33:'汇总文件并在邮件中注明下次会议时间',25:'按文件待办为不同收件人分配任务',13:'查找指定来信并执行其中的协作请求'}
new=[]
for l in P('linux5/office7.log').read_text().splitlines():
 if not l.startswith('TASK '):continue
 k,n,err,empty,pos,changed,drop,*_=json.loads(l[5:]);i=int(k.split('UserTask')[1])
 assert k not in {r[4]for r in A}
 passed=not err and empty is False and pos is True and changed is True and drop is False
 note='可候选，状态判分通过三组对照，仍需检查多余操作与错误参数'if passed else '暂缓，未通过三组对照或模拟环境异常'
 new.append(['OFF-10',k,tags[i],n,str(err),empty,pos,drop,note,url])
assert len(new)==11
save('OFF-10定向补题',[['专项','原题号','考查场景','模拟动作数','运行错误','空操作通过','参考通过','去末步通过','处理理由','来源']]+new)
good=[x for x in new if x[8].startswith('可候选')]
print('office',len(good),[x[1]for x in good])
table=''.join('<tr>'+''.join('<td>'+str(v)+'</td>'for v in [d,n,f'{cur}/{total}',m,k,f'{ver}/{total}'])+'</tr>'for d,n,cur,total,m,k,ver,g,a in domains)
page="""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>薯大师 · 体检覆盖</title><style>body{font:16px/1.6 system-ui;color:#183532;max-width:940px;margin:auto;padding:18px;background:#f5f7f5}a,b,strong{color:#03695f}table{width:100%;border-collapse:collapse;font-size:14px}td,th{text-align:right;padding:9px 4px;border-bottom:1px solid #d8e0de}td:first-child,th:first-child{text-align:left}h2{margin:28px 0 4px}.hint{color:#536961;font-size:14px}details,aside{background:white;border-radius:10px;padding:12px;margin:6px 0;overflow-wrap:anywhere}summary{cursor:pointer;display:flex;justify-content:space-between;flex-wrap:wrap}summary strong{font-weight:500}li{margin:10px 0}button{border:1px solid #03695f;border-radius:20px;padding:7px 13px;color:#03695f;background:white;margin:4px;cursor:pointer}button.active{background:#03695f;color:white}@media(max-width:540px){table{font-size:12px}td,th{padding:6px 2px}body{padding:12px}}</style>
<p>薯大师　/　2026.12.21　/　第三方题目</p><h1>体检能测到什么？</h1>
<aside><b>可以做开关对照试测。暂不宜出全领域总分。</b><p>产品现卷有 30 道第三方题，按旧标签覆盖 24 个专项。剔除以对局胜差冒充金融建模的错类题后，最多 29 题、23 个专项。原 34 道自制视频题不计。建议优先复测 7 道，在明细中标出。</p>
精选池的 109 道可复判题里有 83 道主任务和 26 道函数诊断。83 道里有 26 道已在现卷，其余 57 道未接入。19 道视频只验过答案，12 道安全题只验过正常模拟动作，8 道工作簿仍待 Excel 验证。两列不可相加。</aside>
<table><tr><th>领域</th><th>现卷题</th><th>现卷专项</th><th>其中复判</th><th>主任务复判</th><th>复判专项</th></tr>"""+table+"""<tr><td>合计</td><td>30</td><td>24/68</td><td>26</td><td>83</td><td>34/68</td></tr></table>
<p><a href="体检68专项分布.csv">专项表</a>　<a href="体检题目去重明细.csv">去重明细</a>　<a href="项目复验.html">精选池</a>　<a href="OFF-10定向补题.csv">协作补题</a></p>
<h2>定向补题 · 邮件、日历与协作</h2><p>从 <a href='"""+url+"""'>AgentDojo Workspace</a> 另取 11 道题，断网模拟。下列通过参考、空操作、去末步对照。未计入上表，未发送邮件。</p><ul>"""+''.join('<li>'+x[1]+'　'+x[2]+'</li>'for x in good)+"""</ul>
<h2>逐专项查看</h2><p>展开看题号与证据。现卷列沿用原始分类，FIN-08 仅作追溯。空白专项仍可有待验证材料。</p>
<button class=active>全部专项</button><button>现卷已覆盖</button><button>现卷缺题但已有复判</button><button>两列均空</button>"""+body+"""<script>document.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{document.querySelector('.active').classList.remove('active');b.classList.add('active');document.querySelectorAll('details').forEach(t=>{let x=+t.dataset.x,z=+t.dataset.z;t.hidden=![true,x,!x&&z,!x&&!z][i]})})</script></html>"""
P('体检覆盖.html').write_text(page.replace('以对局胜差冒充金融建模的错类题','实际计算对局胜差的错类题'),encoding='utf8')

assert url in P('体检覆盖.html').read_text(encoding='utf8')
print('link ok')
