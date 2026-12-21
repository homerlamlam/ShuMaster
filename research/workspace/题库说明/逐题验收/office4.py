from sk4 import *
sys.path[:0]=['pkg','deps4']
import ast,zipfile,io,collections,types,traceback,warnings
import fitz,openpyxl,docx,pptx
from PIL import Image
from lxml import etree
warnings.filterwarnings('ignore')
D=json.loads(P('rows.json').read_bytes());ex=json.loads(P('extras.json').read_bytes())
p=path(root('WB')+'src/tools/toolkits.py')
tools=next(n for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.AnnAssign)and n.target.id=='tools_with_side_effects')
scope={'tools_with_side_effects':[types.SimpleNamespace(name=ast.unparse(n))for n in tools.value.elts]}
wb=path(next(r[14]for r in R if r[5].startswith('WB:'))).read_text(encoding='utf8')
assert hashlib.sha256(wb.encode()).hexdigest()=='2f3232424e7ccc1da5ca2950efc0941f49126d5445f8a7438e69d16ebbc6e579'
t=ast.parse(wb);t.body=[s for s in t.body if isinstance(s,ast.FunctionDef)and s.name in ('get_function_name','is_exact_match')]
exec(compile(t,'wb','exec'),scope)
z=zipfile.ZipFile(next(P('../选题实证/上游快照').glob('WordEval*.zip')))
words={d['case_id']:(s.rsplit('/',1)[0]+'/',d)for s in z.namelist()if s.endswith('oracle.jsonl')for d in map(json.loads,z.open(s))}
def props(b):
 a=zipfile.ZipFile(io.BytesIO(b));assert 'word/document.xml'in a.namelist();files={}
 for n in a.namelist():
  if not n.startswith('word/')or n.endswith('/'):continue
  data=a.read(n)
  if n.endswith('.xml'):
   elt=etree.fromstring(data,parser=etree.XMLParser(resolve_entities=False,no_network=True))
   for e in elt.iter():
    for k in list(e.attrib):
     if k.split('}')[-1].startswith('rsid'):del e.attrib[k]
   data=etree.tostring(elt,method='c14n')
  files[n]=hashlib.sha256(data).hexdigest()
 return files
def probe(u):
 p=path(u);s=P(u).suffix.lower();f=p.open('rb')
 try:
  if s=='.pdf':
   with fitz.open(stream=f.read(),filetype='pdf')as book:
    return book.page_count>0 and all(page.rect.width>0 and page.rect.height>0 for page in book)
  if s=='.docx':
   a=docx.Document(f);return bool(a.paragraphs or a.tables or a.inline_shapes)
  if s in ['.xlsx','.xlsm']:
   a=openpyxl.load_workbook(f,read_only=True,keep_links=False);ok=any(next(sh.values,None)!=None for sh in a.worksheets);a.close();return ok
  if s=='.pptx':return bool(len(pptx.Presentation(f).slides))
  if s in ['.png','.jpg','.jpeg','.webp']:Image.open(f).verify();return True
  if s in ['.ipynb','.json']:json.load(f);return True
  if s=='.zip':return False
  if s=='.wav':return f.read(4)==b'RIFF'
  if s=='.psd':return f.read(4)==b'8BPS'
  return p.stat().st_size>0
 except Exception:return False
 finally:f.close()
def evaluate(r):
 k=r[5];src,i=k.split(':',1)
 if src=='WB':
  a=ast.literal_eval(D[k]['outcome']);fn=scope['is_exact_match']
  tests=[fn(b,a)for b in (a,[],a+(a[:1] or ['calendar.create_event.func()']),a[::-1])]
  return ['原判分核心',f'{len(a)} 次目标操作，参考、空白、重复首项、逆序命中 {tests}','按动作排序匹配，需模拟状态与顺序验证，未实际发送或更改数据',tests[:3]==[True,False,False]]
 if src=='WE':
  base,d=words[i];a,b=[props(z.read(base+d[x]))for x in ['input_document','reference_document']]
  changed={n for n in set(a)|set(b)if a.get(n)!=b.get(n)}
  def same(x):return bool(changed)and all(x.get(n)==b.get(n)for n in changed)
  ok=same(b)and not same(a)and not same({})
  return ['文件对照',f'排除编辑会话标记后 {len(changed)} 个差异部件，参考、原件、空包命中 {[same(x)for x in (b,a,{})]}','只用于发现空交付和未编辑，等效排版可能有不同 XML。仍需原生 Word 复放',ok]
 if src=='GD':
  d=D[k];v=ex.get(k,[]);n=len(d['reference_files']or []);A=[probe(u)for u in v];gold=v[n:]
  rub=json.loads(d['rubric_json']or '[]');cnt=sum(bool(t.get('criterion'))for t in rub)
  def ok(files):return bool(gold)and len(files)==len(gold)and all(files)
  return ['文件对照',f'输入可读 {sum(A[:n])}/{n}，参考可读 {sum(A[n:])}/{len(gold)}，量表 {cnt} 条，空交付判定 {ok([])}','格式按文件分别检查。仅作交付门槛，正确性须按量表盲评',all(A) and ok(A[n:]) and not ok([])and cnt>0]
 if src=='WS':
  d=json.loads(path(r[13]).read_bytes());names=d['output_files'];v=ex.get(k,[]);a=sum(probe(u)for u in v)
  def ok(L):return bool(names)and collections.Counter(L)==collections.Counter(names)
  return ['交付约束',f'输入基础读取 {a}/{len(v)}，目标名 {len(names)} 个，匹配、空交、错名命中 {[ok(y)for y in [names,[],[s+".bad"for s in names]]]}','只测提交清单与文件读取，缺独立参考成品，需评审内容',a==len(v)and ok(names)and not ok([])]
 if src=='SK':
  L=[e for e in csv.DictReader(path(skfiles()[1]).open(encoding='utf-8-sig'))if e['skill']==i.split('/')[1]and e['requirement_batch']==i.split('/')[0]]
  v=[round(float(e['one_pass_rate'])-float(e['none_pass_rate']),2)for e in L];n=sum(abs(a-float(e['delta_pp']))<=.011 for a,e in zip(v,L))
  compile(path(r[14]).read_bytes(),'<grader>','exec')
  return ['历史复算',f'原测试可编译，上游 {len(v)} 组开关差值（百分点）{v}，复算相符 {n} 组','非本机复跑。需完整项目与工具链后重放 pytest',bool(L)and n==len(v)]
for r in R:
 try:result=evaluate(r)
 except Exception as e:result=['异常',type(e).__name__,str(e)[:120],False]
 if result:print(json.dumps([r[5],*result]),flush=True)
