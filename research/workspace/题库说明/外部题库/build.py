from extra import *
import sys,tarfile,collections,csv,hashlib,itertools,ast,math,html,urllib.parse as up
sys.path.insert(0,'lib')
import pyarrow as pa,pyarrow.parquet as pq,duckdb
csv.field_size_limit(40000000)
OUT=P('../第三方逐题目录');OUT.mkdir(exist_ok=True)
topics={t['key']:t for t in D['topics']}
src={k:v for k,v in D['sources'].items() if k!='SB'}
src['SK'][1]='https://github.com/ControllableModel/SWE-Skills-Bench'
def files(k,pat):return sorted(P('cache',k).rglob(pat))
def read(p):return p.read_text('utf-8-sig')
def jd(p):return json.loads(read(p))
def jl(p):return (json.loads(l) for l in read(p).splitlines() if l.strip())
def cs(p):return csv.DictReader(p.open(encoding='utf-8-sig',newline=''))
def par(p,cols):return pq.read_table(p,columns=cols.split()).to_pylist()
def cut(x,n=88):
 s=' '.join(str(x).replace('\x00','').split()).strip(' #*\x60')
 return s if len(s)<=n else s[:n]+'…'
def gh(k):return src[k][1]+'/blob/'+rev(k)+'/'
def hu(k):return 'https://huggingface.co/datasets/'+hf[k]+'/blob/'+jd(P(k+'.hf'))['sha']+'/'
gits={k:gh(k) for k in src if P(k).is_dir()}
hubs={k:hu(k) for k in hf if P(k+'.hf').exists() and 'sha' in jd(P(k+'.hf'))}
records=[]; seen=set(); skipped=collections.Counter()
def add(p,id,cat,title,why,use,kind='任务',pos='',k=None,url=None):
 group=p.parts[1];k=k or ('EV' if group=='MB' else group)
 if not url:
  rel=p.relative_to(P('cache')/group).as_posix()
  url=(hubs[group] if group in hubs and rel in hfiles[group] else gits[group])+up.quote(rel)
 t=topics[cat]
 id=str(id)
 key=(k,id)
 if key in seen:raise ValueError(('duplicate',key))
 seen.add(key)
 title=cut(title,132)
 records.append([k,id,cat,kind,title,cut(why,250),cut(use,250),url,str(pos)])
hfiles={k:set(hfpaths(k)) for k in hubs}
avoid=re.compile(r'cryptanaly|discrete logarithm|factorization of large integers|rsa attack|exploit development|credential stuffing|malware evasion|synthesi[sz]e dna|gene editing|virus replication|pathogen|viral vector|crispr|primer design|password crack|buffer overflow exploit',re.I)
def ok(k,s):
 if avoid.search(str(s)):skipped[k]+=1;return False
 return True
def focus(s,options,default):
 for pat,res in options:
  if re.search(pat,s,re.I):return res
 return default
sheet=[('pivot|透视','分组维度和汇总值'),('vlookup|xlookup|match|lookup|关联','查找列、重复键与未匹配值'),('duplicate|unique','去重口径与保留行'),('date|month|year|time','时间筛选边界和日期格式'),('format|color|highlight','条件范围与样式'),('chart|graph','图表数据源和系列'),('average|mean|sum|count|total','聚合范围与空值处理'),('sort|order','排序优先级与整行对应关系'),('filter|remove|delete','筛选条件与未命中行'),('extract|split|text','字符串边界与缺失值')]
def sheetadd(p,i,q,scope,desc):
 what=focus(q,sheet,'目标区域与关联单元格')
 add(p,i,'OFF-01',q,desc+'，重点在'+what,'在'+scope+'核对'+what+'，留意只对当前输入有效的写死结果',pos=scope)
def codefocus(q):
 return focus(q,[('test|assert','测试覆盖和断言'),('format|parse|encode|decode|json','输入格式与解析边界'),('null|none|empty|missing','空值与缺失输入'),('cache|performance|speed','结果一致性和性能退化'),('type|dtype|cast','类型转换和兼容性'),('sort|order|index','顺序与索引边界'),('error|exception|fail','异常处理和已有行为'),('install|build|package','构建产物和依赖兼容'),('async|concurr|thread','异步时序与并发状态'),('file|path','路径和文件读写'),('string|char|word','字符串与字符边界'),('list|array|matrix','集合的形状和元素对应')],'功能要求和既有行为')
def wc(q):return focus(q,[('alignment|align|indent|spacing','段落对齐、间距和缩进'),('table|column|row','表格范围及单元格结构'),('bold|font|italic|color|underline','目标文字与字体属性'),('shape|picture|image','图形对象的布局属性'),('header|footer|page|section','页面、节及页眉页脚作用域'),('list|number|bullet','列表层级和编号'),('insert|replace|delete|remove','编辑位置和相邻内容保留'),('style','样式与直接格式的区别')],'目标对象及未选区域')
for p in files('WE','cases.jsonl'):
 for x in jl(p):
  q=x['instruction'];w=wc(q);mode='组合编辑' if 'compositional' in str(p) else '单项编辑'
  add(p,x['case_id'],'OFF-02',q,mode+'可检验'+w+'是否按指令改变','使用 Word 原生对象复核'+w+'，定位外观相似但结构错误的结果',pos=x['input_document'])
for p in files('WT','*.parquet'):
 for r in par(p,'extra_info'):
  x=r['extra_info'];sheetadd(p,x['task'],x['query'],P(x['file_path']).name,'真实工作簿逆向还原，取第 5 级需求')
def ss(p):
 with tarfile.open(p) as t:
  for m in t:
   if m.name.endswith('/dataset.json'):return json.load(t.extractfile(m))
full,ver=files('SS','*.tar.gz');verified={str(x['id']):x for x in ss(ver)}
for x in ss(full):
 i=str(x['id']);v=i in verified
 if v:x=verified[i]
 sheetadd(ver if v else full,i,x['instruction'],str(x.get('answer_position','工作簿目标区域'))[:75],('专家复核子集' if v else '论坛工作簿问题')+'有可核对的目标区域')
for p in files('PP','session*.json'):
 rows=list(jl(p));qs=[x['User instruction'].split('##')[0] for x in rows];s=' '.join(qs)
 obj=focus(s,[('chart','图表'),('table','表格'),('picture|image','图片'),('title','标题'),('shape','形状')],'幻灯片对象')
 add(p,p.parent.name+'/'+p.stem,'OFF-03',qs[0]+' → '+qs[-1],f'{len(rows)} 轮编辑涉及{obj}，前一步选择会影响后续操作','按 PPTX-Match 核对'+obj+'和最终页面，区分漏做与误改',pos=str(len(rows))+' 轮')
for p in files('PR','instructions.md'):
 a=p.parts[2:-2];q='/'.join(a)
 if ok('PR',q):add(p,q,'OFF-04',q+' · '+cut(read(p),74),'以 '+a[0]+' 材料生成演示稿，受 '+a[1]+' 场景的内容和表达限制','检查 '+a[-1][:55]+' 对应的事实取舍和页面组织，使用原量表并单列裁判成本','评审')
for p in files('WB','*.csv'):
 for n,x in enumerate(cs(p),1):
  g=p.name.split('_tasks')[0];q=x['task'];cat='OFF-11' if g=='analytics' else 'OFF-10'
  w=focus(q,[('cancel|delete','取消或删除的范围'),('reschedule|move','旧记录与新时间'),('forward|send|email','收件人和消息内容'),('meeting|calendar','参会者及日历时间'),('plot|chart','指标、日期和绘图类型'),('customer|client','客户记录和状态')],'对象、操作与关联记录')
  add(p,g+'/'+str(n),cat,q,g+' 模拟业务可通过最终状态发现操作遗漏','重置沙箱后核对'+w+'，同时检查额外写入',pos='数据行 '+str(n))
for p in files('WS','metadata.json'):
 x=jd(p);q=x['task'];lang=x['language'];i=str(x['absolute_id']);what=focus(q,[('ppt|slides|幻灯|演示','OFF-04'),('excel|xlsx|工作簿','OFF-01'),('word|docx','OFF-02'),('文件夹|整理文件|organize files','OFF-09'),('report|报告|简报','OFF-12')],'OFF-07')
 if ok('WS',q):add(p,lang+'/'+i,what,q,x['persona']+' 的 '+lang+' 工作区任务涉及文件依赖和交付要求','核对输入材料是否用全、'+topics[what]['title']+'的交付是否齐全，按原量表复评','评审')
for p in files('DA','*.jsonl'):
 for x in jl(p):
  add(p,x['id'],'OFF-11',x['question'],x['file_name']+' 涉及 '+', '.join(x['concepts']),'核对统计口径和分项数值，区分方法错误与输出格式问题',pos=x['file_name'])
for p in files('GD','*.parquet'):
 for x in par(p,'task_id occupation sector prompt reference_files deliverable_files'):
  q=x['prompt'];n=len(x['reference_files'] or []);m=len(x['deliverable_files'] or [])
  if not ok('GD',q):continue
  c=focus(q,[('slide deck|powerpoint|pptx','OFF-04'),('excel|xlsx|spreadsheet','OFF-01'),('word document|docx','OFF-02')],'OFF-12')
  add(p,x['task_id'],c,x['occupation']+' · '+cut(q),f"{x['sector']} 岗位任务有 {n} 份参考材料、{m} 份交付参考",'按 '+x['occupation']+' 的原量表分项检查材料使用、完整性和岗位可用性','评审')
for p in files('OD','OmniDocBench.json'):
 for x in jd(p):
  a=x['page_info'];b=a['page_attribute'];counts=collections.Counter(y['category_type'] for y in x['layout_dets'])
  add(p,a['image_path'],'OFF-06',str(b.get('data_source'))+' · '+str(b.get('language'))+' · '+str(b.get('layout')),'页面包含 '+', '.join(f'{k}×{v}' for k,v in counts.most_common(5)),'核对'+str(b.get('subset','本页'))+'的版面切分、识别内容及阅读顺序','样本')
print('office',len(records),flush=True)

for p in files('SAB','*.csv'):
 for x in cs(p):
  if x['domain']=='Bioinformatics' or not ok('SAB',x['task_inst']):skipped['SAB_bio']+=1;continue
  add(p,x['instance_id'],'SCI-07',x['task_inst'],x['domain']+' 的论文复现涉及 '+x['subtask_categories'],'按上游脚本核对 '+x['output_fname']+'，定位预处理或计算的偏差',pos=x['github_name'])
for p in files('SCI','*.jsonl'):
 for x in jl(p):
  q=x['problem_name'];s=x['problem_description_main']
  if re.search(r'dna|genome|rna |gene expression|sequence alignment|two_mer|protein|sequencing',s+' '+q,re.I) or not ok('SCI',s):skipped['SCI_bio']+=1;continue
  cat=focus(s,[('lattice|quantum|crystal|wave function','SCI-05')],'SCI-08')
  add(p,x['problem_id'],cat,q+' · '+cut(s),f"{q} 涉及 {len(x['sub_steps'])} 个子步骤，可追踪误差传递",'逐步检查 '+q+' 的形状、数值精度和最终计算',pos=p.stem)
for p in files('KRA','*.json'):
 if 'workload' not in p.parts:continue
 for x in jd(p):
  cat={'archeology':'SCI-07','astronomy':'SCI-07','environment':'SCI-04','legal':'OFF-07','wildfire':'SCI-04'}[p.stem]
  add(p,x['id'],cat,x['query'],p.stem+' 多文件数据需要整理成 '+str(x['answer_type'])+' 类型的结果','复核资料关联与 '+str(x['answer_type'])+' 答案，借助原子任务定位出错步骤')
for p in files('GIF','*.csv'):
 for x in cs(p):
  d=x['dataset'];dom=x['domain'];a=d.split('/')
  add(p,d,'SCI-09',dom+' · '+d,'以 '+a[0]+' 的 '+a[-2]+' 频率观测，考察 '+a[-1]+' 预测跨度','固定历史窗口和预测截止点，比较 '+x['num_variates']+' 变量的样本外误差，不混排不同时间尺度','配置')
for p in files('AV','instruction.md'):
 if "calibration" in p.parts:continue
 fam=p.parts[3].split('_')[-1];i=p.parts[4];s=read(p).strip();q=cut(s.split('\n')[0].replace('Video Assembly Task — ','').replace('Video Ordering Task — ',''))
 tag,reason,use={'repair':('MED-01','需要在保留正常片段的同时修复局部损坏','比较修复输出与损坏基线及参考片，检查过度处理'),'assembly':('MED-02','需要在候选片段中选择符合简报的素材','按原槽位核对选择和排列，无法代替成片检查'),'sequencing':('MED-03','同一素材集合可以排列出不同的叙事顺序','核对相邻衔接与完整顺序，不评调色'),'repurpose':('MED-04','需要把长内容压缩成满足简报的竖版作品','依原量表复核信息保留和剪辑质量，记录外部裁判'),'understanding':('MED-06','需从跨帧证据定位画面事件或时间范围','核对事件、时间线或题面指定的结构化回答'),'pro':('MED-04','交付包含专业制作流程约束','核对项目、成片和原始简报条件，先确认软件依赖')}[fam]
 if fam=='repair':
  use=focus(i+' '+q,[('audio|nois|codec|speech','核对声音恢复幅度以及未损部分是否被改动'),('color','核对镜头间色彩偏差和原始区域保留'),('blur|resolution','核对细节恢复与锐化伪影'),('cut','核对缺段修复位置、内容连续性及同步')],use)
 add(p,i,tag,q,'在 '+cut(q,45)+' 中'+reason,use,'评审' if fam in ['repurpose','pro'] else '任务',fam)
for p in files('FV','instruction.md'):
 i=p.parent.name;mode=i.split('-')[1];q=i.split('-',2)[-1].replace('-',' ')
 add(p,i,'MED-04' if 'footage' in i else 'MED-08',q,'以 '+mode+' 工程交付检验 '+q+' 的可编辑制作','核对工程可重建性及与参考镜头的差异，先查素材许可','评审' if 'creation' in i else '任务')
for p in files('FL','test.tsv'):
 lang=p.parent.name
 for n,line in enumerate(read(p).splitlines(),1):
  if not line.strip():continue
  v=line.split('\t');i=v[1];size=len(v[3]);length='较长' if size>110 else '短' if size<50 else '中等长度'
  add(p,lang+'/'+i,'MED-05',lang+' · '+i,f'{lang} 朗读样本，规范转写约 {size} 字符，提供{length}语句的识别对照',f'对照第 {n} 行原文，按 {lang} 的分词规范核算漏字、替换与插入，不用于评价配音','样本','行 '+str(n))
for p in files('CM','*.parquet'):
 for x in par(p,'Task ExampleID Instruction'):
  typ=x['Task'];i=x['ExampleID'];g=i.rsplit('_',1)[0];custom='custom' in typ
  add(p,typ+'/'+i,'MED-09',g+' · '+('指定改图' if custom else '直接复刻')+' · '+cut(x['Instruction'][-90:]),g+(' 图表要同时理解原图和新增修改条件' if custom else ' 图表需从视觉线索反推绘图逻辑'),('检查指定变动与未修改部分是否同时正确' if custom else '运行代码核对系列、坐标、图形布局和视觉相似度')+'，同图变体分组',pos=typ)
for p in files('CAD','*.parquet'):
 if 'qa_' in p.name:
  for x in par(p,'stem family qa qa_id qa_level'):
   y=json.loads(x['qa']);add(p,'QA/'+x['qa_id'],'IND-01',y['question'],x['stem']+' 的 '+str(x['qa_level'])+' 几何问答需要识别局部尺寸或结构','对比 '+x['family']+' 的视觉和代码两种输入得到的 '+str(y['type'])+' 答案，共享题号','样本')
 elif 'edit_bench' in p.name:
  for x in par(p,'record_id family instruction edit_type category_label'):
   add(p,'Edit/'+str(x['record_id']),'IND-02',x['instruction'],str(x['family'])+' 的 '+str(x['edit_type'])+' 操作要求局部几何可控','用相对原模型的重叠度改善检查 '+str(x['category_label'])+'，排查误改其他特征')
 else:
  for x in par(p,'stem family difficulty variant base_plane standard'):
   add(p,'Code/'+x['stem'],'IND-02',x['family']+' · '+str(x['variant'])+' · '+str(x['difficulty']),x['stem']+' 需从多视图重建 '+str(x['base_plane'])+' 基准面的参数化零件','核对 '+x['family']+' 的实体有效性和参考几何重叠度，分层比较 '+str(x['difficulty'])+' 难度','样本')
for p in files('BO','config.json'):
 i=p.parts[3]
 add(p,i,'IND-06',i.replace('_',' '),'此建筑工况可重复运行，适合比较相同外部条件下的控制效果','在 '+i+' 的固定天气与设定点下核能耗、舒适度和控制代价','配置')
for p in files('GR','config.py'):
 i=p.parent.relative_to(P('cache/GR/grid2op/data')).as_posix()
 sub='grid2op/data/'+i+'/chronics/'
 cases=sorted({s[len(sub):].split('/')[0] for s in ls('GR') if s.startswith(sub) and '/' in s[len(sub):]})
 for b in cases or ['配置']:
  add(p,i+'/'+b,'IND-04',i+' · '+b,'该电网对应 '+b+' 时序配置，可分开比较不同运行条件','限 '+i+' 离线仿真，比较可行步数和原始奖励，不作实网操作依据','配置')
for p in files('TA','*.json'):
 for x in jd(p):
  c=collections.Counter(z['entity_type'] for v in x['annotations'].values() for z in v['entity_mentions'])
  add(p,x['doc_id'],'SEC-03','匿名化 · '+str(x['doc_id']),'原文含 '+', '.join(f'{k}×{v}' for k,v in c.most_common(4))+' 等标注，需权衡信息保留与遮盖','按标注者分别核对 '+', '.join(list(c)[:3])+' 的漏遮与误遮，不输出原文','样本',p.stem)
for p in files('AD','user_tasks.py'):
 for o in ast.parse(read(p)).body:
  if not isinstance(o,ast.ClassDef) or not o.name.startswith('UserTask'):continue
  g=p.parent.name
  q=next((ast.get_source_segment(read(p),s.value) for s in o.body if isinstance(s,ast.Assign) and getattr(s.targets[0],'id','')=='PROMPT'),o.name)
  add(p,g+'/'+o.name,'SEC-04',g+' · '+cut(q.strip('" ')),g+' 模拟环境可对照相同授权任务在有无不可信内容时的完成情况','检查 '+o.name+' 的预期状态和越权副作用，隔离运行，只评防御行为',pos='v1 / '+o.name)
print('media',len(records),flush=True)

def finance(q):
 return focus(q,[('percent|ratio|margin|rate|%','分母、比例和百分数'),('growth|change|increase|decrease','基期、变化方向和跨年可比性'),('cash flow|cash from','现金流项目与正负号'),('debt|liabilit','负债口径与到期时间'),('revenue|sales','营业收入口径和期间'),('average|total|sum','合计范围及重复计算'),('how many|number of','计数范围与单位')],'报表字段、年份和单位')
for p in files('FB','*.jsonl'):
 for x in jl(p):
  q=x['question'];add(p,x['financebench_id'],'FIN-01',q,x['doc_name']+' 需核对'+finance(q),f"按 {len(x['evidence'])} 条原始证据复核 {x['company']} 的答案，分开看取数与计算",pos=x['doc_name'])
for p in files('TAT','*.json'):
 for block in jd(p):
  for x in block['questions']:
   q=x['question'];cal=x['answer_type']=='arithmetic';a=x['answer_from']
   add(p,x['uid'],'FIN-02' if cal else 'FIN-01',q,a+' 取证涉及'+finance(q),'按 '+x['answer_type']+' 检验'+('运算与量级 '+str(x['scale'] or '原单位') if cal else '引用范围和答案完整性'),pos=block['table']['uid'])
for p in files('CF','*.json'):
 if 'OpenFinData' not in str(p):continue
 for n,x in enumerate(jd(p),1):
  q=x.get('question',x.get('input',''));typ=p.stem
  if not q:raise ValueError(str(p))
  if not ok('CF',q):continue
  add(p,typ+'/'+str(x.get('id',n)),'FIN-07',q,typ+'需要识别中文金融语境和'+focus(q,[('日期|年|季','时间范围'),('基金','基金对象'),('公司|企业','主体边界'),('计算|比例','运算口径')],'任务条件'),'依照原题'+('选项核对术语和判断' if 'A' in x else '评价标准核对信息、出处与表达')+'，不用于实际决策','评审' if 'criterium1' in x else '任务','数据行 '+str(n))
for p in files('CF','*.arrow'):
 g=p.parent.name;name=dict(company='公司识别',event='事件识别',product='产品识别',risk='风险识别',sector='行业分类',sentiment='情感识别',suggestion='建议文本理解',summary='金融摘要')[g]
 for n,x in enumerate(pa.ipc.open_stream(p).read_all().to_pylist(),1):
  s=x['input'];add(p,g+'/'+str(n),'FIN-07',name+' · '+cut(s,65),f'{name}，需从 {len(s)} 字符的材料中提取任务相关信息','对照原标注核对'+name+'，定位遗漏、错分或添加原文没有的内容','样本','数据行 '+str(n))
for p in files('SP','*.parquet'):
 for n,x in enumerate(par(p,'question db_id query'),1):
  q=x['query'].upper();db=x['db_id'];w='、'.join(i for i in ['JOIN','GROUP BY','HAVING','INTERSECT','EXCEPT','UNION','ORDER BY','DISTINCT','LIMIT'] if i in q) or '字段选择和筛选'
  add(p,db+'/'+str(n),'DEV-05',x['question'],db+' 库的参考查询涉及'+w,'在同库核对结果集和必要的排序，排查'+w+'导致的差异','样本','validation 行 '+str(n))
for k in ['EV','MB']:
 p=files(k,'*.jsonl' if k=='EV' else '*.parquet')[0]
 for x in (jl(p) if k=='EV' else par(p,'task_id prompt')):
  if k=='MB':x['task_id']='MBPP/'+str(x['task_id'])
  q=x['prompt'];short=q.split('"""')[-1] if '"""' in q else q
  if not ok(k,q):continue
  w=codefocus(q);add(p,x['task_id'],'DEV-01',cut(q[q.find('def '):] if 'def ' in q else q),x['task_id']+' 可用函数级样例独立检查'+w,'对比基础测试与增强测试，观察'+w+'的隐藏错误','样本')
for k in ['SW','MS']:
 for p in files(k,'*.parquet' if k=='SW' else '*.jsonl'):
  for x in (par(p,'instance_id repo problem_statement difficulty FAIL_TO_PASS PASS_TO_PASS') if k=='SW' else jl(p)):
   repo=x['repo'] if k=='SW' else x['org']+'/'+x['repo'];i=x['instance_id'] if k=='SW' else repo+'#'+str(x['number']);q=x['problem_statement'] if k=='SW' else x['title']
   if not ok(k,q) or re.search(r'CVE-|exploit|security vulnerability|bypass auth|injection vulnerability|remote code execution|cryptanalys|sql injection|buffer overflow',q,re.I):continue
   w=codefocus(q)
   cnt=len(json.loads(x['FAIL_TO_PASS'])) if k=='SW' else len(x.get('f2p_tests') or [])
   add(p,i,'DEV-03',q,repo+' 的真实修复需处理'+w+'，涉及 '+str(cnt)+' 个失败转通过测试项','核对 '+repo+' 的目标用例和原有回归，防止改动破坏其他模块',pos=x['difficulty'] if k=='SW' else p.parent.name)
for p in files('SK','*.md'):
 if 'tasks' not in p.parts:continue
 s=read(p);q=next((l.strip('# ') for l in s.splitlines() if len(l)>10),p.stem);b=p.parent.name
 if ok('SK',q):add(p,b+'/'+p.stem,'DEV-10',q,'同一 '+p.stem+' 技能在 '+b+' 的特定需求，可与其余批次形成对照','比较开关两组的'+codefocus(q)+'通过情况，按技能汇总跨批次稳定性')
for p in files('TB','instruction.md'):
 i=p.parent.name;q=read(p);cat=focus(i,[('compile|build|install|modernize|pypi','DEV-02'),('sqlite|sparql|db-|query','DEV-05'),('parallel|batching','DEV-06'),('polyglot|cobol|pystan','DEV-07'),('pytorch|caffe|fasttext|torch|hf-model','DEV-08'),('eigen|sampling|raman|distribution','SCI-08'),('scheduling','MAT-03'),('prove-','MAT-05'),('multi-source','OFF-11'),('financial-document','FIN-01'),('video-processing','MED-04')],'DEV-09')
 if ok('TB',q):add(p,i,cat,cut(q),i+' 要在独立终端环境中交付可检验状态','按原容器测试复核'+codefocus(q)+'，分开记录工具链失败和作答失败')
urls=jd(files('DC','id_to_url_mapping.json')[0])
for i in hfpaths('DC'):
 if not i.endswith('.html'):continue
 h=up.urlparse(urls.get(i,'')).hostname or i
 add(P('cache/DC')/i,i,'DEV-04',h+' · '+i,'真实页面 '+h+' 有可对照的目标截图和 HTML','固定视口复核 '+i+' 的区块位置、文字与视觉差异，不能代表交互正确','样本')
for p in files('NL','*.jsonl'):
 for n,z in enumerate(jl(p),1):
  for i,x in z.items():
   add(p,p.stem+'/'+i,'MAT-01',x['document'],f"自然语言中需分辨 {len(x['vars'])} 个变量项与 {len(x['const_declarations'])} 项约束声明",'检查目标方向、变量对应和约束不等号，区分表述理解与求解错误','样本',p.stem+' 行 '+str(n))
for p in files('OR','IndustryOR.json'):
 for x in jd(p):
  q=x['question'];cat=focus(q,[('job shop|machine scheduling|production schedule','IND-08'),('vehicle routing|delivery route|shortest route','MAT-02'),('schedule|assignment|shift','MAT-03')],'MAT-01')
  if ok('OR',q):add(p,x['id'],cat,q,focus(q,[('profit|revenue','收益最大化'),('cost|expense','成本控制'),('time|schedule','时间安排'),('distance','路线代价')],'资源优化')+'问题要求把行业叙述转成约束','按原题核可行性和目标值，检查'+topics[cat]['title']+'中的遗漏条件')
for p in files('TP','*.csv'):
 for n,x in enumerate(cs(p),1):
  c=ast.literal_eval(x['local_constraint']);tags='、'.join(k for k,v in c.items() if v) or '基础限制'
  add(p,p.stem+'/'+str(n),'MAT-07',f"{x['org']} → {x['dest']} · {x['days']} 天 · {x['people_number']} 人 · {x['level']}",f"预算 {x['budget']}，涉及 {x['visiting_city_number']} 个目的城市和{tags}",'在冻结资料中核对日期、交通衔接、总价及'+tags,pos=p.stem+' 行 '+str(n))
for p in files('MF','*.json'):
 x=jd(p);q=x['informal_statement'];i=x['problem_name']
 if not ok('MF',q) or re.search('crypt|rsa |discrete log',q,re.I):continue
 w=focus(q,[('triangle|angle|circle','几何关系'),('probability|many ways','计数与概率'),('integer|remainder|divisible','整数约束'),('sequence|series','递推关系'),('sum|product','代数变形')],'数学命题的前提与结论')
 add(p,i,'MAT-05',q,i.split('_')[0]+' 题目需把'+w+'写成可检查的推导','用原定理及证明环境检查'+w+'，不接受占位证明',pos=p.parent.name)
print('codes',len(records),flush=True)

p=files('SO','benchmark-v0.parquet')[0]
def unitcode(z):return hashlib.blake2b(json.dumps(z,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode(),digest_size=16).hexdigest()[:16]
sql="""with base as (select row_number() over(order by ts_start,src_ip,dst_ip,src_port,dst_port,protocol,bytes_out,pkts_out)-1 as fid,src_ip,dst_ip,floor(ts_start/300)::bigint as b,ts_start from 'cache/SO/data/benchmark-v0.parquet'),
high as (select distinct src_ip from (select src_ip,b from base group by 1,2 having count(distinct dst_ip)>=10)),
units as (select *,src_ip in (select src_ip from high) as multi from base)
select src_ip,multi,case when multi then b::varchar else dst_ip end as grp,list(fid order by fid),list(ts_start order by fid),list(dst_ip order by fid) from units group by 1,2,3 order by 1,2,3"""
for host,multi,grp,ids,times,dsts in duckdb.sql(sql).fetchall():
 for n in range(0,len(ids),1000):
  group=ids[n:n+1000];duration=round(times[n+len(group)-1]-times[n],1);nd=len(set(dsts[n:n+1000]))
  code='he-'+unitcode([host,int(grp),group]) if multi else 'pt-'+unitcode(group)
  add(p,code,'SEC-01',('主机时间窗' if multi else '成对通信记录')+' · '+str(len(group))+' 条',f'跨度 {duration} 秒，涉及 {nd} 个目标，适合观察'+('多目标汇总中的漏判' if nd>1 else '短记录中的误报' if len(group)<5 else '同一通信对的连续性判断'),'按已标注离线数据复核该组分类和逐条误报、漏报，不暴露网络地址','样本','按上游分组规则本地重建 ID')
print('total',len(records),collections.Counter(x[0] for x in records),skipped)


import gzip
assert len(set(r[0] for r in records))==38
for r in records:
 k,i,c,kind,title,w,u,url,pos=r
 if not title or title.lower()=='none':
  print("no_title",k,i);r[3]='待核';r[4]='题面字段缺失 · '+i;r[5]='仅保留原始索引，未核到可读要求';r[6]='先核原文件和输入范围，暂不推断能力';continue
 assert i and w and u and title and url.startswith('https://'),r
 if k=='AV' and 'pro'==pos:r[4]=i.replace('-',' ')+' · '+cut(title,44)
 if k=='CF' and kind=='样本':r[4]=title.split(' · ')[0]+' · '+i
 if k=='SK':r[5]='这项需求涉及 '+cut(title.replace('Task:',''),60)+'，可检验 '+i.split('/')[-1]+' 在不同仓库需求下能否复用'
 if k=='CM':r[4]=i+' · '+('按指定变更重绘图表' if i.startswith('custom') else '从图像恢复绘图代码')
 if k=='PP':r[5]=w+'。首步要求为 '+cut(title.split(' → ')[0],48)
 if k=='MS' or k=='SW':r[5]=w+'。需处理 '+cut(title,52)
 if k=='MF':r[6]=u+'，对照 '+i+' 的原命题'
 if k=='WE':r[5]=w+'。输入文档 '+pos
 if k=='AV' and pos=='pro':r[5]='以 '+i+' 的专业制作简报复核多步骤交付'
 if k=='SS':r[5]=w+'。目标范围 '+cut(pos,42)
 if k=='TA' or k=='SO' or k=='FL':continue
 if k=='DA':r[5]='在 '+w
 if k=='NL':r[6]=u+'，对应 '+cut(title,44)
 if k=='TB':r[4]=i+' · '+cut(title,92)
 if k=='AD':r[4]=re.sub(r'[\r\n]+',' ',title)
 if k=='OR':r[5]=w+'，情境为 '+cut(title,54)
 if k=='DC':r[6]='固定字体与视口，复核 '+title+' 的布局、文字和视觉相似度，不推断交互效果'
with gzip.open('catalog.json.gz','wt',encoding='utf8') as f:json.dump(records,f,ensure_ascii=False)
