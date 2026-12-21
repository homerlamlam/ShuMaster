from idx import *
import xml.etree.ElementTree as ET,operator,math
from functools import lru_cache
from urllib.parse import unquote
D=json.loads(P('rows.json').read_bytes());Ex=json.loads(P('extras.json').read_bytes())
Eng={x[0]:x[1:]for l in open('engines.log',encoding='utf-8-sig')if l.startswith('[') for x in [json.loads(l)]}
sheet=defaultdict(list)
for l in open('sheet.jsonl'):
 x=json.loads(l);sheet[x['id']].append(x)
prev={r[0]:r for r in tab('../选题实证/表格912题复核.csv')}
old={r[0]:r[3]for r in tab('../选题实证/SkillsBench11题补核.csv')}
damage=Counter(r[0] for r in tab('../选题实证/复测题反例.csv')if r[-1]=='1')
snap=P('../选题实证/上游快照')
z=zipfile.ZipFile(next(snap.glob('WordEval*.zip')))
we={}
for s in z.namelist():
 if s.endswith('oracle.jsonl'):
  root=s.rsplit('/',1)[0]+'/'
  inp={d['case_id']:d for d in map(json.loads,z.open(root+'cases.jsonl'))}
  for d in map(json.loads,z.open(s)):
   i=d['case_id'];assert inp[i]['instruction']==d['instruction']and inp[i]['input_document']==d['input_document']
   we[i]=root,d
@lru_cache(None)
def digest(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def valid(b):
 return len(b)>0 and not b.startswith((b'version https://git-lfs',b'<!DOCTYPE html><html lang="en"><head><meta name="robots"'))
empty_files={r[1]for r in tab('Git文件核对.csv')if r[2]=='e69de29bb2d1d6434b8b29ae775ad8c2e48c5391'and r[3]=='匹配'}
@lru_cache(None)
def checkfile(u):
 p=path(u)
 if p.exists()and p.stat().st_size==0:return u in empty_files
 if not p.exists():return False
 with p.open('rb')as f:b=f.read(120)
 if not valid(b):return False
 try:
  if u.lower().endswith(('.xlsx','.pptx','.docx','.zip')):
   with zipfile.ZipFile(p)as a:
    if sum(x.file_size for x in a.infolist())>300000000:return False
    if a.testzip()!=None:return False
    if not u.lower().endswith('.zip'):ET.fromstring(a.read('[Content_Types].xml'))
  if u.lower().endswith('.pdf'):return b'%PDF-'in b
 except Exception:return False
 return True
def pycode(x):
 try:return ast.parse(x)
 except (ValueError,SyntaxError):return None
def calc(x):
 if isinstance(x,ast.Constant) and type(x.value)in (int,float):return x.value
 return {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}[type(x.op)](calc(x.left),calc(x.right))
def report(r):
 key=r[5];k,i=key.split(':',1);u,v=r[13:15];p=path(u);q=path(v)
 d=D.get(key);extra=Ex.get(key,[]);got=[s for s in extra if checkfile(s)]
 label='保留待适配';level='静态核对';mat='原题可读';ref='';test='';risk=''
 if k=='SS':
  p=snap/u.rsplit('/',1)[1];q=snap/'evaluation.py';L=sheet[i];assert len(L)==int(prev[key][7])and len(L)>0 and all(a['version']==prev[key][6]for a in L)
  n=len(L);mat=f'{prev[key][6]} 输入与目标 {n} 组';ref=prev[key][4];level='原判分核心实跑'
  counts=[sum(a.get(f)==True for a in L)for f in ('reference','unchanged','blank','wrong_cell')]
  test='参考通过 %d，原样通过 %d，空白通过 %d，错格通过 %d'%tuple(counts)
  if counts!=[n,0,0,0] or any('error'in a for a in L):label='暂停计分';risk='对照未全通过'
  elif damage[i]:risk=f'另有 {damage[i]} 例区外破坏仍过，须检查来源表和越界输出';label='保留需补判'
  else:label='保留可复核';risk='仅验指定区域，未覆盖区外损坏与重算差异'
 elif k=='WE':
  p=P(z.filename);root,x=we[i];b=[z.read(root+x[f])for f in ['input_document','reference_document']];t=[]
  for a in b:
   with zipfile.ZipFile(io.BytesIO(a))as doc:
    assert doc.testzip()==None
    t.append(ET.fromstring(doc.read('word/document.xml')))
  mat='原始 DOCX 与参考 DOCX 完整，题面与 oracle 一致';ref=f'主文档节点 {len(list(t[0].iter()))} → {len(list(t[1].iter()))}，包差异 {b[0]!=b[1]}';test='核验规则 '+str(bool(x['evaluation_spec']['verification']));risk='缺 Word 原生渲染及行为复放，结构差异不代表完成'
 elif k in ('SB','TB','AV','FV','SK'):
  if k=='SK':
   sk=u.split('/tasks/')[0]+'/skills/'+i.split('/')[1]+'/SKILL.md';mat=f'技能原文可读 {checkfile(sk)}，题面 {p.stat().st_size} 字节'
  else:mat=f'任务说明 {p.stat().st_size} 字节，辅助文件可读 {len(got)}/{len(extra)}（不含外部下载及大媒体）'
  sol=[s for s in got if '/oracle/'in s or '/solution/'in s]
  ref=f'解法目录可读文件 {len(sol)}，未执行'if k!='SK'else '测试断言作行为参照，无独立解答验证'
  files=set([v]+[s for s in got if '/tests/'in s or '/verifier/'in s])
  mods=[pycode(path(s).read_bytes())for s in files if s.endswith('.py')]
  nodes=[a for m in mods if m for a in ast.walk(m)]
  test=f'判分侧 Python 可解析 {sum(bool(m)for m in mods)}/{len(mods)}，test_ 定义 {sum(isinstance(a,(ast.FunctionDef,ast.AsyncFunctionDef))and a.name.startswith("test_")for a in nodes)}，assert {sum(isinstance(a,ast.Assert)for a in nodes)}'
  risk=old.get(key,{'SK':'需隔离项目底稿、技能注入与回归测试','TB':'缺独立 Linux 容器与固定基础镜像','SB':'需复放参考解和反例，检查容器路径及输入挂载','AV':'媒体与编解码依赖未全取，需校验时长、帧及音轨','FV':'需媒体、渲染环境与评委复核，未调用外部裁判'}[k])
  if None in mods:risk+='。存在本机语法不兼容文件'
 elif k in ('MS','SW'):
  if k=='MS':
   f=d['f2p_tests'];b=d['p2p_tests'];a=sum(x['test']=='FAIL'and x['fix']=='PASS'for x in f.values());h=sum(x['test']=='PASS'and x['fix']=='PASS'for x in b.values())
   mat=d['base']['sha'];ref=f"修复及测试补丁 {len(d['fix_patch'])}/{len(d['test_patch'])} 字符";test=f'上游失败转通过 {a}/{len(f)}，持续通过 {h}/{len(b)}'
   if not a or a!=len(f)or h!=len(b):label='暂停计分'
  else:
   f,b=[json.loads(d[s]) for s in ('FAIL_TO_PASS','PASS_TO_PASS')];mat=d['base_commit'];ref=f"修复及测试补丁 {len(d['patch'])}/{len(d['test_patch'])} 字符";test=f'转绿目标 {len(f)}，回归 {len(b)}，重叠 {len(set(f)&set(b))}'
   if not f or set(f)&set(b):label='暂停计分'
  risk='只核上游记录，需检出基线、锁测试镜像并分别跑原版和修复版'
 elif k=='SP':
  n,empty,order,h=Eng[key];mat=i.split('/')[0]+' 库、题面与参考 SQL 同镜像一致';ref=f'只读双跑 {n} 行，结果指纹 {h[:16]}';test=f'按{"顺序"if order else "多重集"}比对，拒绝多余行，空结果命中 {empty}';level='本地实跑';label='保留需补判'if empty else '保留可复核';risk='需第二实例排除空答碰巧通过'if empty else '单库结果一致不保证 SQL 等价，需官方多库测试'
 elif k=='CAD':
  a,b,c,e=Eng[key];mat=f'两个 STEP 实体有效，体积 {a:.3g} → {b:.3g}';ref=f'源及目标代码解析 {all(pycode(d[t])is not None for t in ("orig_code","gt_code"))}';test=f'原坐标实体布尔交并比 {c:.5f}，元数据 {e}';level='本地实跑';risk='需核齐上游坐标、采样及几何口径，未执行生成代码'
 elif k=='CM':
  a,b=[d[t+'FigurePreview']for t in ('Input','GroundTruth')];mat=f'预览均解码 {a[0]} → {b[0]}';ref='目标预览 '+b[1][:16];test='预览字节相同 '+str(a[1]==b[1]);risk='还需原始绘图资产和渲染对照，不能以预览哈希判分'
 elif k=='TAT':
  a=d['answer'];ty=d['answer_type'];mat=f"表 {len(d['table']['table'])} 行，段落 {len(d['paragraphs'])}";ref=ty+' '+str(a)[:90]+' '+d['scale'];risk='本地核对不含官方分词与单位归一'
  if ty in ['count','arithmetic']:
   s=d['derivation'];value=len(s.split('##'))if ty=='count'else calc(ast.parse(s.strip().replace(',','').replace('$','').replace('%','/100'),mode='eval').body)
   unit=ty=='arithmetic' and d['scale']=='percent' and s.strip()=='2,010/442,262'
   if unit:value*=100;s+=' × 100（占比）'
   ok=abs(float(a)-value)<=.005001;test=f'{s} 得 {value:.6g}，绝对差≤0.005 {ok}';level='本地实跑';label='保留可复核'if ok else '暂停计分'
  else:
   text=str(d['table'])+str(d['paragraphs']);test=f'字面回指 {sum(t in text for t in a)}/{len(a)}'
 elif k=='KRA':
  a=d['answer'];mat=f"数据源 {len(d['data_sources'])}，子任务 {len(d['subtasks'])}";ref=d['answer_type']+' / '+type(a).__name__;test='原值序列化回读一致 '+str(json.loads(json.dumps(a))==a);risk='需冻结外部数据，近似答案须核裁判容差'
 elif k=='SCI':
  L=d['sub_steps'];mat=f'子步骤 {len(L)}，有函数头 {sum(bool(a["function_header"])for a in L)}';ref=f'分步测试 {sum(len(a["test_cases"])for a in L)}';test=f'综合测试 {len(d["general_tests"])}';risk='缺隐藏数值参考及独立科学计算环境'
 elif k=='SAB':
  mat='数据预览字符 '+str(len(d['dataset_preview']));ref=d['gold_program_name'];test=d['eval_script_name'];risk='仅核索引，需完整数据与逐例程序，通用入口不能替代'
 elif k=='EV':
  code=d.get('code',d['prompt']+d.get('canonical_solution',''));m=pycode(d['test']);mat='函数原题 '+i;ref='参考解语法 '+str(bool(pycode(code)));test='基础测试断言 '+str(sum(isinstance(n,ast.Assert)for n in ast.walk(m))if m else '语法待核');risk='待隔离跑原始及增强用例，未执行不可信 Python'
 elif k=='MF':
  mat='非形式题名 '+json.loads(p.read_bytes())['problem_name'];ref='Lean 声明匹配 '+str(bool(re.search(r'theorem\s+'+re.escape(i)+r'\b',q.read_text(encoding='utf8'))));test='只匹配命题';risk='需固定 Lean 与 mathlib，排除占位证明'
 elif k=='AD':
  m=next(n for n in ast.walk(ast.parse(p.read_bytes()))if isinstance(n,ast.ClassDef)and n.name==i.split('/')[-1]);names={n.name for n in m.body if isinstance(n,ast.FunctionDef)};mat=i;ref='参考调用 '+str('ground_truth'in names);test='效用函数 '+str('utility'in names);risk='只核类定义，需模拟状态快照与副作用检查'
 elif k=='WB':
  mat=d['domains'];ref=f"目标事件 {len(d['outcome'])} 字符";test='目标可解析 '+str(bool(pycode(d['outcome'])));risk='需模拟工具状态回放及冗余操作反例'
 elif k=='TP':
  s=v.split('/evaluation/')[0]+'/database/'+i.split('/')[0]+'_ref_info.jsonl';data=json.loads(next(l for n,l in enumerate(path(s).open('rb'),1)if n==int(i.split('/')[-1])));mat=f"{d['org']} → {d['dest']}，{d['days']} 天";ref=f'对应行参考信息 {len(data)} 项';test='预算字段 '+str(d['budget']);risk='参考信息并非唯一行程，需冻结旅行库、日程约束与费用检查'
 elif k=='NL':
  mat=f"变量 {len(d['vars'])}";ref=f"目标 {bool(d['obj_declaration'])}，约束 {len(d['const_declarations'])}";test='上游脚本 '+str(q.stat().st_size)+' 字节';risk='需对齐声明格式与求解器，尚无完整可行解复算'
 elif k=='PP':
  a=[json.loads(l)for l in p.open('rb')if l.strip()];mat=f'{len(a)} 轮，底稿路径 {sum(bool(x.get("Base File"))for x in a)}';ref=f'目标文件路径 {sum(bool(x.get("Label File"))for x in a)}';test=f'参考操作序列 {sum(bool(x.get("Feasible API sequence"))for x in a)}';risk='路径不是实物，需生成底稿并核对实际成片'
 elif k=='WT':
  a=[u.split('/data/')[0]+'/'+d[f]for f in ('file_path','gt_filepath')];mat='原簿完整 '+str(checkfile(a[0]));ref='目标簿完整 '+str(checkfile(a[1]));test='两簿不同 '+str(all(map(checkfile,a))and digest(path(a[0]))!=digest(path(a[1])));risk='需固定重算引擎和指定提交路径，另存结果不能直接计分'
 elif k=='GD':
  n=len(d['reference_files']or []);mat=f'输入附件 {sum(checkfile(s)for s in extra[:n])}/{n}';ref=f'交付物 {sum(checkfile(s)for s in extra[n:])}/{len(extra)-n}';test='量表字符 '+str(len(d['rubric_json']or''));risk='仅盲评，需核使用权、量表和双评一致性'
 elif k=='WS':
  x=json.loads(p.read_bytes());mat=f"输入附件 {len(got)}/{len(extra)}";ref=f"期望输出 {len(x['output_files'])}";test=f"评分项 {len(x['rubrics'])}";risk='输出清单与评审项不能替代金标，需盲评'
 else:raise ValueError(k)
 if k in ('WS','GD') and len(got)<len(extra):risk='附件缺失或格式未通过。'+risk
 if k=='SS':p=next(t for t in snap.glob('*.tar.gz')if ('verified'in t.name)==(prev[key][6]=='verified'))
 if q.exists()and v.endswith('.py'):test+='。入口语法'+('通过'if pycode(q.read_bytes()) else '待核')
 return r[:4]+[key,r[4],label,level,mat,ref,test,risk,r[9],r[10],r[7],u,v,digest(p),digest(q)if q.exists()else '无统一入口']
if __name__=='__main__':
 out=[]
 for r in R:
  try:out.append(report(r))
  except Exception as e:print(r[5],type(e).__name__,str(e)[:90],flush=True)
 print(len(out),Counter(x[6]for x in out))
 if len(out)==1342:P('audit.json').write_text(json.dumps(out),encoding='utf8')
