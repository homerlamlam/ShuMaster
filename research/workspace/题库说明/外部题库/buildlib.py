from extra import *
import sys,tarfile,collections,csv,hashlib,itertools,ast,math,html,urllib.parse as up
sys.path.insert(0,'lib')
import pyarrow as pa,pyarrow.parquet as pq,duckdb
csv.field_size_limit(40000000)
OUT=P('../第三方逐题目录');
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
