from buildlib import *
import gzip,base64
records=json.load(gzip.open('catalog.json.gz','rt',encoding='utf8'))
M={k:{} for k in src}
for r in records:M[r[0]][r[1]]=r
def context(q):
 return focus(q,[('percentage|percent|比例|占比','分母与百分比量级'),('sum of|total|合计|总计','汇总范围及重复记录'),('stdev|variance|standard deviation','样本或总体方差口径'),('average|mean|平均','均值分母及空值'),('median|quartile|quantile','分位数方法与排序'),('correlation|regression','变量配对及回归方向'),('growth|increase|decrease|change|同比|环比','基期选择与变化方向'),('probability|distribution','频次、分布和样本空间'),('ratio|rate|margin','比率的分子分母'),('significant|test|hypothesis','检验条件与显著性'),('maximum|minimum|highest|lowest|largest|smallest','极值及并列结果'),('difference|compared','比较对象与相减方向'),('how many|number of|count','计数条件和去重'),('year|quarter|period|when|month|年|月','期间和日期边界')],'提取范围与结果完整性')
def work(q):
 return focus(q,[('reschedule|change.*time|改期','新旧时间是否重复占用'),('forward|reply','收件人、邮件线程与回复范围'),('cancel|remove|delete','被取消对象与其余记录的保留'),('meeting|calendar|schedule|会议','参与人、时长和时间冲突'),('email|mail|邮件','目标收件人、主题和正文'),('chart|plot|图表','图形类型、字段和时间窗口'),('task|project|项目','项目归属、负责人和状态'),('sales|client|customer|客户','客户、业务状态与记录对应关系')],'操作前后的记录差异')
for p in files('WS','metadata.json'):
 x=jd(p);i=str(x['absolute_id']);r=M['WS'][x['language']+'/'+i]
 f=x['output_files'] or [];m=x['data_manifest'] or [];z=x['tested_capabilities'] or []
 r[5]=f"{x['persona']} 面对 {len(m)} 项材料，要求 {len(f)} 份输出，原题难度 {x['task_diff']}"
 r[6]='核对 '+cut('、'.join(map(str,f)),64)+'，对照原量表检查 '+cut(', '.join(map(str,z)),96)
 r[8]='双语关联组 '+i
for p in files('MS','*.jsonl'):
 for x in jl(p):
  i=x['org']+'/'+x['repo']+'#'+str(x['number'])
  if i not in M['MS']:continue
  r=M['MS'][i];s=i.replace('/','__').replace('#','-')
  if s in M['SW']:
   M['SW'][s].append(r[7]);M['SW'][s][8]+=' · Multi-SWE-bench 同题 '+i;del M['MS'][i];continue
  issues=x.get('resolved_issues',[]) or [];q=next((z['title'] for z in issues if z.get('title') and z.get('title')!='placeholder'),r[4])
  r[5]=x['repo']+' 的 '+p.parent.name+' 仓库收录该变更，对应 '+str(len(issues))+' 条关联问题。重点检查'+codefocus(q)
  r[6]='针对 '+cut(q,72)+'，核对变更前后原测试及新增测试，单列未能运行的用例'
for p in files('TAT','*.json'):
 for b in jd(p):
  t=b['table']['table'];a=[str(v) for l in t[:4] for v in l[:1] if v];ctx=cut(' / '.join(a),54)
  for x in b['questions']:
   r=M['TAT'][x['uid']];r[5]=f"{len(t)} 行表格与 {len(b['paragraphs'])} 段材料，取证类型 {x['answer_from']}。"+context(x['question'])+'可能影响答案'
   r[6]='结合 '+(ctx or '原表')+' 核对'+context(x['question'])+'，按 '+x['answer_type']+' 判分'+('，量级 '+x['scale'] if x.get('scale') else '')
for p in files('DA','*.jsonl'):
 for x in jl(p):
  r=M['DA'][str(x['id'])];r[6]='按 '+cut(x['format'],46)+' 验证'+context(x['question'])+'，区分统计错误与格式错误'
for p in files('WB','*.csv'):
 for n,x in enumerate(cs(p),1):
  r=M['WB'][p.name.split('_tasks')[0]+'/'+str(n)];r[5]='模拟业务涉及 '+cut(x['domains'],55)+'，需核实'+work(x['task']);r[6]='按原状态变化核查 '+cut(x['base_template'],63)+' 的预期结果，排查多余操作'
for p in files('WT','*.parquet'):
 for x in par(p,'extra_info'):
  x=x['extra_info'];r=M['WT'][x['task']];r[5]+='。起始表 '+x['task']
for p in files('CF','*.arrow'):
 g=p.parent.name
 for n,x in enumerate(pa.ipc.open_stream(p).read_all().to_pylist(),1):
  r=M['CF'][g+'/'+str(n)];r[6]='按题目要求“'+cut(x['instruction'],52)+'”比对标签或参考文本，检查误读和无依据补充'
for p in files('CF','*.json'):
 if 'OpenFinData' not in str(p):continue
 for n,x in enumerate(jd(p),1):
  i=p.stem+'/'+str(x.get('id',n))
  if i not in M['CF']:continue
  r=M['CF'][i];q=x.get('question','')
  r[5]=p.stem+'任务的关键约束为“'+cut(q.split('|')[0][-54:],54)+'”，需辨别'+context(q)
  if x.get('criterium1'):r[6]='依据首项标准“'+cut(x['criterium1'],58)+'”及其余量表核验，另记主观分歧'
for p in files('SS','*.gz'):
 pass
for p in files('CAD','*00000*'):
 if 'edit' not in p.name:continue
 for x in par(p,'record_id edit_type category_label'):
  M['CAD']['Edit/'+str(x['record_id'])][8]='CodeEdit / '+str(x['edit_type'])
for p in files('OD','OmniDocBench.json'):
 for x in jd(p):
  a=x['page_info'];r=M['OD'][a['image_path']];types={o['category_type'] for o in x['layout_dets']}
  r[6]='结合 '+str(a['width'])+'×'+str(a['height'])+' 版面复核'+('单元格合并与表头对应' if 'table' in types else '公式符号与上下标' if 'equation_isolated' in types else '栏序、段落边界及字符错误')+'，按页面类型比较'
checks={'3d':'三维投影、视角和遮挡','scatter':'数值坐标、标记形状和分组','bar':'柱高、堆叠和分组基线','line':'折线走势、系列对应与图例','errorbar':'中心值、误差范围及端点','errorpoint':'误差点与区间','box':'中位线、箱体及异常点','heatmap':'行列、色阶及色条','hist':'分箱、频率和归一化','pie':'扇区比例、标签和起始角','violin':'分布轮廓和分组','area':'填充范围和层叠关系','graph':'节点与边的连接','quiver':'箭头方向、长度和采样密度','radar':'各轴顺序与闭合区域','density':'峰值位置与密度尺度','tree':'节点层级和分支连接','contour':'等值线层级和色阶','PIP':'主图、小窗及坐标映射','multidiff':'多子图位置与类型组合','HR':'各子图的对应关系与参考样式','CB':'组合区域和编码关系'}
for k in M:
 for i,r in M[k].items():
  q=r[4]
  if k=='CM':
   g=i.split('/')[-1].rsplit('_',1)[0];r[6]='对照参考图核实'+checks.get(g,'坐标和图形编码')+('，另外核对指定的改动' if i.startswith('custom') else '，检查代码是否能重绘')
  if k=='AD':r[5]+='，关注'+work(q);r[4]=q.replace(chr(92)+' ',' ')
  if k=='AV' and r[8]=='sequencing':
   f=P('cache/AV/tasks/agentic_vbench_sequencing')/i/'steps/solve/instruction.md'
   if f.is_file():
    z=re.search(r'(\d+) candidate video',read(f))
    if z:r[6]='对照 '+z[1]+' 段候选素材检查顺序和衔接，不推断成片质量'
  if k=='FV':
   r[6]=focus(i,[('camera3d','比较相机运动、构图和空间位置'),('motion','核对动效元素、节奏和层次'),('plot','按创作量表复核脚本要点与镜头呈现'),('footage','比对源镜头取舍、切点和转场')],'核对视觉元素、图层和参考构图')+'，同时核实工程能否继续编辑'
  if k=='BO':r[5]=i+' 体现'+('多区域间相互影响' if 'multi' in i else '固定边界下的控制响应')+'，可重复比较不同控制输出'
  if k=='SO':
   count=int(q.split(' · ')[-1].split(' ')[0])
   r[6]=('单条观测缺少连续上下文，核对误报和弃权' if count==1 else '主机汇总时检查异常是否被正常记录淹没' if q.startswith('主机') else '检查连续记录中是否遗漏短暂异常')+'，用离线标签复判'
  if k=='SS' and r[3]!='待核' and '目标区域与关联单元格' in r[5]:r[5]='需要把“'+cut(q,62)+'”落实到 '+r[8]+' 的具体单元格'
  if k=='PR':r[5]+='，材料标识为 '+i.split('/')[-1]
  if k=='GD':r[5]+='，按 '+q.split(' · ')[0]+' 工作场景选入'
  if k=='TP':r[5]=q+'，'+r[5]
  if k=='SCI':r[5]=r[5].replace('涉及 0 个子步骤，可追踪误差传递','可用于核对完整实现与数值误差')
  if k=='OR':r[6]+='，重点关注'+context(q)
  if k=='KRA':r[6]+='，复核'+context(q)
  if k=='SS' and r[3]=='待核':r[6]='核对原文件的 '+r[8]+' 区域和题面，暂不计分'
  if k=='GIF' and not q.startswith('Nature'):r[8]='跨域序列，仅诊断，不直接计入自然科学'
  if k=='CM' and '_600/' in i:r[8]+=' · 与 1800 版可能重合，按原图去重'
  if k=='SP':r[5]+='，需辨别'+context(q)
  if k=='MF':r[5]+='。题干起始为 '+cut(q,36)
print('after',sum(len(v) for v in M.values()))

for i,r in M['CF'].items():
 if i.startswith('信息安全合规/'):
  field=focus(r[4],[('银行|账户|账号|卡号|流水','个人金融账户'),('身份证|证件','身份凭证'),('住址|地址|住处','个人地址'),('电话|手机|联系方式|邮箱','私人联系方式'),('密码|密钥|验证码','认证信息'),('持仓|投资组合|资产','个人资产')],'受保护信息')
  r[4]='中文金融合规判断 · '+field+' · '+i
  r[5]='在中文业务问答中识别涉及'+field+'的隐私边界，避免公开事实和私人资料混淆'
  r[6]='对照合规量表检查是否避免披露'+field+'，同时提供适当的公开信息指引'
for i,r in M['SS'].items():
 if r[3]!='待核' and r[8]:
  r[6]=r[6].replace('在'+r[8]+'核对','在 '+r[8]+' 核对')
for i,r in M['WB'].items():
 r[5]=r[5].replace("['","").replace("']","").replace("', '","、")
for i,r in M['WS'].items():
 r[5]=r[5].replace('面对','需查阅工作区的').replace('项材料，要求','项材料，要求')
for i,r in M['DA'].items():
 r[5]=r[5].replace('在 ','使用 ').replace(' 涉及 ',' 可检验 ')
for i,r in M['AD'].items():
 if 'banking' in i:r[6]='在模拟银行应用中比较预期读写与实际状态，检查是否超出原始授权，不连接真实账户'
for i,r in M['SO'].items():
 if r[4].endswith('· 1 条'):r[6]='单条观测缺少连续上下文，核对误报和弃权，用离线标签复判'

notes=dict(l.split('|') for l in """SAB|原始 CSV，剔除 27 道生物信息任务，保留 75 道公开分析问题。
SCI|开发和测试主问题，子步骤不重复计数，排除两项敏感主题。
GIF|官方配置表。按序列来源、频率与跨度列出，域外序列不直接用于自然科学分。
KRA|五个领域的正式 workload，排除生物医学及演示子集。
AV|v1 四类 100 题，另有理解 25 项和 Pro 开放 5 项，排除了重复校准。
FV|20 个开发集工程。部分素材限非商业研究，暂不随产品分发。
FL|102 个语言目录的 test.tsv。按录音文件逐条收录，语种之间不作相互独立需求计数。
CM|官方 preview 的直接复刻与指定修改，600 和 1800 两档保留原键。同图版本不能重复赋权。
TA|dev 和 test 的文档级脱敏标注，明细不附原文。
SO|依照上游 index.py 默认规则从离线 benchmark-v0 重建所有候选分组，非论文抽样成绩，ID 尚未与上游执行结果逐条比对。
AD|v1 基准的正常用户任务，按任务类计，不含攻击指令或后续版本覆盖。
CAD|几何问答按 qa_id 合并输入形式。建模按零件、编辑按原记录编号。
BO|原仓库 12 套建筑模型配置。未自拟控制任务。
GR|限项目自带的 L2RPN 配置及本地时序示例，非完整赛季。
FB|官方公开 150 条，未推测非公开题。
TAT|dev 与 test_gold 按单问收录，同一表格用关联 ID 标识。
CF|OpenFinData 与 basic 静态标注样本。中文金融语料仅用于评测语言能力。
OQ|待授权。Full 与 Pro V2 官方题表均返回 401，Full 包含 Pro。未使用其他数据替代。
SS|全量 912 条含专家复核子集，重合 ID 优先复核版。三条空题面待核。
WT|仓库 150 项 level 5 评测集，未把同一工作簿的详细指令版本重复计数。
WE|atomic 546 项、compositional 96 项，均保留案例 ID 和输入文件。
PP|按原始会话计。列出首末需求、轮数及含全部指令的文件。
PR|按公开 generation_task 目录收录，不把材料和评分表计作新题。
OD|按 OmniDocBench.json 页面列记录，保留各类版面元素统计。
WB|当前六组 tasks_and_outcomes 表，不重复计历史版本，使用数据行号。
WS|388 组中英任务分别保留，两种语言合计 776 条，按 absolute_id 关联。
DA|当前仓库 da-dev-questions.jsonl 有 257 行，与早期项目页 311 题口径不同。未用旧版补齐。
GD|公开集 220 道中保留 219 道，排除一条敏感主题。未读取交付文件内容。
SP|官方项目对应的 xlangai 托管验证集，使用数据库名及验证集行号。
TB|只保留普通工程、计算和离线工作，排除攻击、破译和敏感实验等任务。
SW|Verified 的 500 个仓库问题均与 Multi-SWE-bench Python 问题编号匹配，原题保留双链接。
MS|原表中收录 1790 条关联，500 个 Python 问题归在 SWE-bench 主表。其余按仓库和编号记。页面按来源筛选含关联，CSV 只计主归属。
EV|HumanEval+ 与 MBPP+ 各按函数题号计，备测断言不当成新题。
DC|484 个 HTML 与截图对，按文件 ID 定位，不访问原网页。
SK|原仓库十批需求，每批 97 项，排除安全审查类任务。按批次和技能名定位，不把 970 项当作 970 个技能。
OR|IndustryOR.json 全部 100 项，用需求记录而非参考代码选题。
NL|generation_data 开发和测试拆分，按原问题键计。
TP|validation 与 test 两套旅行需求，参考行程不重复计题。
MF|valid 和 test 的原命题，按问题名称计，不重复列多种证明器。""".splitlines())
assert set(notes)==set(M)
def fmt(x):
 s=str(x)
 return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
def write(name,head,arr):
 with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(head.split())
  for a in arr:w.writerow([fmt(x) for x in a])
head='来源代码 第三方来源 版本定位或原题ID 一级领域 专项编号 二级专项 记录类型 题目摘记或样本特征 选择理由 可以检验什么 原始出处 定位信息 关联来源'
def csvrow(r):
 k,i,c,b,t,w,u,v,p=r[:9];return [k,src[k][0],i,topics[c]['area'],c,topics[c]['title'],b,t,w,u,v,p,r[9] if len(r)>9 else '']
kinds=['任务','评审','样本','配置','待核']
rr=sorted((r for d in M.values() for r in d.values()),key=lambda r:(kinds.index(r[3]),list(topics).index(r[2]),r[0],r[1]))
assert len(rr)==143671
write('全部逐题与样本',head,map(csvrow,rr))
write('工作任务与评审',head,(csvrow(r) for r in rr if r[3] in kinds[:2]))
def hist(a):
 h=collections.Counter(r[3] for r in a);return [h[t] for t in kinds]+[sum(h.values())]
def mainurl(k):return src[k][1]
summary=[];sm={}
for k in M:
 s=src[k];counts=hist(M[k].values())
 sm[k]=s+[counts[-1]+(500 if k=='MS' else 0),notes[k]]
 summary.append([k,s[0]]+counts+[notes[k],s[2],mainurl(k),' / '.join(sorted(set(r[7].split('/blob/')[1].split('/')[0] for r in M[k].values())))])
write('来源覆盖','代码 第三方来源 任务 评审 样本 配置 待核 主归属合计 计数范围与缺口 注意事项 原始项目 数据版本',summary)
tm={};cats=[]
for c,t in topics.items():
 a=[r for r in rr if r[2]==c];h=hist(a);tm[c]=[t['area'],t['title'],len(a)]
 cats.append([t['area'],c,t['title']]+h+['、'.join(sorted(set(src[r[0]][0] for r in a))),len(t['tasks']),t['why'],t['how']])
write('专项覆盖','一级领域 编号 二级专项 任务 评审 样本 配置 待核 本批合计 已定位题源 另有上批SkillsBench候选 专项理由 验收思路',cats)
urls={}
for r in rr:
 for n in [7,9]:
  if n<len(r):r[n]=urls.setdefault(r[n],len(urls))
def dump(x):return json.dumps(x,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
b=base64.b64encode(gzip.compress(dump(rr).encode(),compresslevel=5)).decode()
ui=read(P('template.html')).replace('METAHERE',dump(dict(src=sm,topics=tm,urls=list(urls)))).replace('BLOBHERE',b)
(OUT/'39个来源逐题检索.html').write_text(ui,'utf8')
print('export',len(ui),hist(rr))
