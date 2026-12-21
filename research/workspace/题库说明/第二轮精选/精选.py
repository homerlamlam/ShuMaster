from pathlib import Path
import itertools,csv,json,re,collections,base64,gzip,hashlib,statistics
D=Path(__file__).resolve().parent
A=D.parent/'首轮筛选'
V=D.parent/'选题实证'
def read(p):
 with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.reader(f))[1:]
def save(name,header,data):
 with (D/(name+'.csv')).open('w',encoding='utf-8-sig',newline='')as f:
  w=csv.writer(f);h=header.split('|');w.writerow(h)
  for row in data:
   assert len(row)==len(h)
   w.writerow(["'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s for s in row])
topics={t[1]:t for t in read(A/'68专项汇总.csv')}
allrows=read(A/'保留清单.csv')
hot={r[0]for r in read(V/'优先复测明细.csv')}
ev={r[0]:r for f in ['表格912题复核','WordEval642题复核','SkillsBench81题复核','工程576题历史难度'] for r in read(V/(f+'.csv'))}
assert len(ev)==2211 and len(hot)==13
gap={'IND-08':'原排产题只作调度复测，需先固定求解时间和环境','SCI-09':'现有条目是预测配置，缺带截止日、留出观测和误差基准的完整原题','SEC-01':'时间窗记录不能独立检验离线异常报告，缺固定标签和误报基线','SEC-02':'现有核对证据不足，缺逐项清单及可验证的公告映射','SEC-03':'只有标注，缺同时评估漏遮与过遮的文本交付任务','FIN-07':'现有材料受使用范围限制，等可用的中文财报原题','FIN-08':'胜差规则题与财务能力不符，待核分类','OFF-04':'有职业盲评题，缺可验证内容和文件结构的自动验收','OFF-12':'有交付量表，需独立评审，缺完整自动验收','MAT-01':'有建模诊断，缺涵盖建模、求解与可行性验证的完整交付','MED-04':'跳跃分析不等于成片剪辑。长改短候选只进盲评','FIN-02':'旧题的指定文件和另存稿判分不同，先做交付诊断'}
def cap(s,pat,default=''):
 m=re.search(pat,s,re.I);return m[1] if m else default
def intent(s):
 for k,p in [('透视汇总','pivot|subtotal'),('查找匹配','lookup|match|vlookup|index\\('),('多表合并','merge|combine|consolidat|multiple sheet'),('时间处理','date|month|time|year|daily'),('去重','duplicate|unique'),('条件统计','sum|average|total|count|percent|mean'),('拆分与提取','split|extract|separat|pars'),('排序与筛选','sort|filter'),('删除与清理','remove|delet|clean'),('样式与格式','format|color|style|font'),('形状与图像','image|picture|shape|chart'),('表格','table|cell|row|column'),('标题','title|heading'),('查找','find|search|list|show|which|when|what'),('消息与发送','send|email|message|reply|forward'),('更改','edit|update|change|replace|move'),('新建','create|add|book|schedule|insert')]:
  if re.search(p,s,re.I):return k
 return '其他操作'
def family(r,e):
 k,t,g,x,i=r[10],r[13],r[31],r[22],r[11]
 if k=='CM':return r[8].split(' / ')[-1]+' · '+('变更重绘' if 'customized' in i else '按图复刻')
 if k=='CAD':return cap(x,r' · ([^；]+)')+' · '+('逆向'if 'rev' in i else '正向')
 if k=='TP':return t.split('·',1)[-1].strip()
 if k=='WE':return e[6]+' · '+e[5]+' · '+cap(r[14],r'可检验(.{1,22}?)是否',intent(t))
 if k=='SS':return r[8]+' · '+intent(t)+' · '+('含宏需求'if re.search('macro|vba',t,re.I)else '常规')+' · '+('含公式'if int(e[14])else '静态值')
 if k=='WT':return cap(r[14],r'重点在([^。]+)',intent(t))
 if k=='WB':return g+' · '+r[8].split(' / ')[-1]
 if k=='PP':return g+' · '+intent(t)+' · '+('长流程'if int(cap(x,r'共 (\d+)','0'))>=10 else '短流程')
 if k=='AD':return g+' · '+intent(t)
 if k in ('MS','SW'):return g+' · '+cap(r[14],r'(?:重点检查|需处理)([^，。]{2,24})',intent(t))
 if k=='SK':return g
 if k=='MF':return g+' · '+cap(i,r'(algebra|numbertheory|geometry|induction|combinatorics)', '综合')+' · '+('等式' if '=' in t else '其他命题')
 if k=='KRA':return g+' · '+i.split('-')[1]+' · '+r[8].split(' / ')[-1]
 if k=='SAB':return x.split('，')[0]+' · '+r[8].split(' / ')[-1].split(',')[0]
 if k=='WS':return r[8]+' · '+cap(x,r'，(\w+?)；')
 if k=='GD':return r[8]
 if k=='SP':return g+' · '+('聚合' if re.search('how many|count|total|average',t,re.I) else '排序' if re.search('most|least|first|highest|largest|lowest',t,re.I)else '查询')
 if k=='NL':return x.split('，目标')[0]
 if k=='EV':return g+' · '+cap(t,r'\b(list|tuple|dict|matrix|string|number|array|word|integer|sequence|sublist|pair|palindrome|element|character)s?\b','其他函数').lower()
 if k=='TAT':return r[8]+' · '+cap(t,r'\b(percentage|percent|change|difference|increase|total|average|ratio|year|net|revenue)\b','其他').lower()
 if k=='AV':return r[8]+' · '+cap(t,r'(audio|codec|noise|speech|color|sound|video|music|frame|text|count|light|blur|scene|motion|dialogue|camera)',t).lower()
 return i
def lane(r):return {'评审另列':'盲评','专项诊断':'诊断'}.get(r[2],'任务')
def assess(r):
 u,k,t,x=r[0],r[10],r[13],r[22];e=ev.get(u)
 fact=x;step=r[39];hold='';rank=0
 if k=='SB':
  fact=e[5];step=e[-1]
  if e[4] in ('暂缓','只作交付诊断','只作调度复测'):hold=e[4]+'。'+fact
  if u=='SB:sales-pivot-analysis':hold='上游与本机判分脚本存在差异，先对齐评分口径'
 if k=='SS':
  fact=e[3]+'。'+e[4];step=e[-1]+'。'+r[29]
  if e[2] in ('判分异常','暂缓','弱判分','示例待核','参考含错误值'):hold=fact
  if e[2]=='需另核' and re.search('漏|不检查|未检查|不一致|不符|未验|未覆盖|不在验收|未核|无法|歧义|不明确|缺少|不清|验收范围却|不能仅|覆盖不到|已给出|拼写不同',e[3]):hold=fact
  rank=int(e[7])+int(e[6]=='verified')
 if k=='WE':
  fact=e[3];rank=int(e[10])
  if e[2]=='先查外部关系':hold='存在外部关系，须先隔离并核授权'
 if k in ('SW','TB'):
  fact+=f'。历史两组通过率 {e[7]}% 和 {e[8]}%，仅作难度线索'
  rank=3 if all(0<float(y)<100 for y in e[7:9])else 0
  if tuple(map(float,e[7:9])) in ((0,0),(100,100)):hold='历史两组均处于极端通过率，先查难度和环境'
 if k=='MS' and re.search('修复/回归记录 0/|/0，|测试补丁 0',x):hold='缺修复、回归记录或测试补丁，需先补验证'
 if k=='PP' and '参考 API 序列 0' in x:hold='参考操作链缺失'
 if k=='CM' and '参考代码 0' in x:hold='缺参考绘图程序'
 if k=='SK' and ('文本检出 0 ' in x or '测试文件 0' in x):hold='需先定位本题可执行断言'
 if k=='SAB' and 'Computational Chemistry' in x:hold='专业实验依赖与适用范围待独立审查'
 if u=='TB:video-processing':hold=gap['MED-04']
 if k in ('TB','SK','SW','MS','SCI','SAB','MF','EV','SB') and re.search(r'\b(cve|vulnerabilit\w*|exploits?|attack|bypass|malware|ransomware|injection|crypt\w*|encryption|decrypt\w*|rsa|discrete log|factori[sz]ation|elliptic curve|path traversal|protein|genom\w*|viral|virus|pathogen|biolog\w*|DNA|RNA|mutation|toxic\w*|drug|antibod\w*)\b',t+' '+r[11],re.I):hold='专门范围需另审，不列入通用复测'
 if k=='AV' and r[6]=='MED-06' and any(v in r[11] for v in ('6dof','joint-trajectory','object-reconstruction','predeath-trajectories','lineage-census')):hold='主要交付为轨迹或结构重建，先确认与事件计数的适配性'
 if k=='TB' and r[6]=='DEV-09' and r[11] in ('adaptive-rejection-sampler','bn-fit-modify','chess-best-move','circuit-fibsqrt','custom-memory-heap-crash','extract-elf','extract-moves-from-video','gcode-to-text','kv-store-grpc','merge-diff-arc-agi-task','mteb-leaderboard','mteb-retrieve','path-tracing','path-tracing-reverse','portfolio-optimization','regex-chess','reshard-c4-data','schemelike-metacircular-eval','tune-mjcf','winning-avg-corewars','write-compressor'):hold='终端仅是执行环境，需另核算法、建模或工程专项归属'
 if u in hot:assert not hold,u
 return family(r,e),fact,step,hold,rank
C=collections.Counter
groups=collections.defaultdict(list);meta={};source={};out=[];summary=[]
for r in allrows:
 u=r[0];assert u not in source
 source[u]=r;meta[u]=assess(r)
 groups[r[6],lane(r),r[10],meta[u][0]].append(u)
def quality(u):
 r=source[u]
 return (int(r[18]),meta[u][4],int(r[20]),int(not r[33].startswith(('近似','同规范'))))
def size(u):
 r=source[u];k=r[10]
 if k=='CM':return int(cap(r[22],r'预览字节 (\d+)','0'))
 if k=='TP':return int(cap(r[14],r'预算 (\d+)','0'))
 if k=='PP':return int(cap(r[22],r'共 (\d+)','0'))
 return len(r[13])
adapters={
'SS':'锁定工作簿版本，补查区外值、公式重算与格式','WT':'分别复算原始表和改变输入后的公式','PP':'复现操作序列，同时比对实际幻灯片','GD':'先核交付参考和量表，安排独立盲评','WS':'隔离工作区，隐藏量表，双语变体同组','SP':'装载原库和语义等价测试库，仅限只读查询','NL':'单独评分变量、约束与目标','TAT':'核单位、数值尺度和表文引用','EV':'隔离运行函数测试与扩展断言','AV':'核源视频和时间轴，固定解码版本，盲评与脚本分开','FV':'冻结工程依赖并核对渲染结果','CM':'冻结字体及渲染栈，分查数据、标注与视觉','AD':'使用离线模拟服务，核任务达成与授权边界','CAD':'固定几何内核，对比编辑前后尺寸和未改特征','SW':'隔离仓库，复现失败基线再跑修复与回归断言','MS':'锁定仓库基线与语言工具链，复跑回归补丁','SK':'隔离技能环境，分批次验证指定技能的增益','WE':'原生 Word 隔离副本验证对象与不可变条件','TP':'冻结交通、住宿和价格库，逐条复核硬约束','SAB':'核原论文输入、参考输出与容差','SCI':'逐步核数值参考和容差，隔离执行','KRA':'核数据表、子步骤与最终答案字段','TB':'离线镜像复跑，分离环境异常与失败','SB':'固定原输入与判分摘要，先复跑正反例','MF':'固定 Lean 及数学库，禁止占位证明','WB':'重置模拟状态，核目标操作与无关状态变化'}
picked={};tie={};seen=set()
def material(u):
 r=source[u]
 return r[31] if r[10]=='CM' else ev[u][13] if r[10]=='WE' else u
for key,ids in sorted(groups.items(),key=lambda kv:(len(kv[1]),kv[0])):
 valid=[u for u in ids if not meta[u][3]]
 if not valid:continue
 mid=statistics.median(map(size,valid))
 def order(u):return (u in hot,material(u) not in seen,quality(u),-abs(size(u)-mid),hashlib.sha256(u.encode()).hexdigest())
 best=max(valid,key=order);seen.add(material(best));picked[best]=1
 for u in valid:
  if u in hot:picked[u]=1
  elif u!=best:tie[u]=best
for u,r in source.items():
 fam,fact,step,hold,rank=meta[u];l=lane(r)
 label='原13题' if u in hot else ('专项精选' if l=='任务' else l+'精选') if u in picked else '待核' if hold else '备选'
 n=len(groups[r[6],l,r[10],fam])
 why=('上轮已列复测，保留原限制。' if u in hot else '本组唯一候选。' if n==1 else f'同组 {n} 条，按验收证据和代表性优先排查。') if u in picked else ('暂缓。'+hold+'。' if hold else '同组先查 '+tie[u]+'，本题留作轮换或复验。')
 why+=r[14]
 out.append([r[5],r[6],r[7],l,label,u,r[9],r[13],fam,why,r[15],fact,step,r[40],r[28] or r[26],r[23],r[25],r[2],tie.get(u,''),r[31],r[41],r[26],r[44],r[45],adapters[r[10]],n])
order=['原13题','专项精选','盲评精选','诊断精选','备选','待核']
out.sort(key=lambda r:(list(topics).index(r[1]),order.index(r[4]),r[6],r[8],r[5]))
h='领域|编号|专项|类型|去向|题号|来源|题目摘记|比较组|本轮理由|考察能力|核验线索|下一步|原题|判分入口|使用边界|声明|首轮|同组优先题|上游关联组|原始定位|评分方法|文本指纹|材料指纹|适配验收|组大小'
for code,t in topics.items():
 z=[r for r in out if r[1]==code];main=[r for r in z if r[3]=='任务' and r[5]in picked];o=C(r[4] for r in z)
 assert len(z)==int(t[4]) and sum(r[3]=='任务'for r in z)==int(t[6])
 g=gap.get(code,'')
 if not main and not g:g='现有主任务待核，见逐题限制'
 refs='、'.join(dict.fromkeys(r[6]for r in main))
 summary.append([t[0],code,t[2],len(z),int(t[6]),len(main),o['原13题'],o['盲评精选'],o['诊断精选'],o['备选'],o['待核'],refs,g,t[-2],t[-1],'、'.join(r[5]for r in main[:4])])
 print(code,t[2],len(main),o['盲评精选'],o['诊断精选'],refs[:30],g[:8])
assert len(out)==19564 and sum(row[4]=='原13题'for row in out)==13 and all(v in picked for v in tie.values())
save('68专项总览','领域|编号|专项|保留总数|任务候选|任务精选含原13|原13题|盲评精选|诊断精选|备选各类|待核各类|任务精选来源|主任务缺口|目的|应核要点|任务示例',summary)
save('逐题去向',h,out)
for label in ('任务','盲评','诊断'):
 save(label+'精选',h,[r for r in out if r[3]==label and r[5]in picked])
print(C((r[3],r[4])for r in out),C(source[u][10]for u in picked))
save('适配任务','专项|专项名|题源|精选类型|数量|验收动作|抽查题号',[[c,topics[c][2],k,l,len(z),z[0][24],z[0][5]] for (c,k,l),it in itertools.groupby(sorted((r for r in out if r[5]in picked),key=lambda x:(x[1],x[6],x[3])),lambda x:(x[1],x[6],x[3]))for z in [list(it)]])
pack=[summary,[r[:16]+[r[18],r[24],r[17]]for r in out]]
raw=json.dumps(pack,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
if (D/'模板.html').exists():(D/'专项选题.html').write_text((D/'模板.html').read_text('utf-8-sig').replace('DATA_HERE',base64.b64encode(gzip.compress(raw.encode(),mtime=0)).decode()),'utf8')
print('areas',sum(bool(t[5])for t in summary),sum(any(t[j]for j in (5,7,8))for t in summary))
