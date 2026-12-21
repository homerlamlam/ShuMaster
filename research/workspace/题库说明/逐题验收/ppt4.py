from sk4 import *
import ast,io,types,contextlib,tempfile,shutil
media=tempfile.TemporaryDirectory(dir='.')
shutil.copyfile(path(root('PP')+'test/pics/none.png'),P(media.name)/'none.png')
sys.path[:0]=['pkg','deps4']
from pptx import Presentation
s=path(root('PP')+'src/ppt_executor.py').read_text(encoding='utf8')
assert hashlib.sha256(s.encode()).hexdigest()=='0ed7a164b831ea2ff20f259ecbf189506ea37292c45c2ba6e998d31ebbf8607c'
t=ast.parse(s);ban={'API_executor','save_state','load_state','save_ppt'}
t.body=[n for n in t.body if not isinstance(n,ast.If)and getattr(n,'name','')not in ban and getattr(n,'module','')!='src']
assert not any(isinstance(n,ast.Call)and ast.unparse(n.func)in ('eval','exec','open')for n in ast.walk(t))
allow={n.name for n in t.body if isinstance(n,ast.FunctionDef)and n.lineno>=next(x.lineno for x in t.body if getattr(x,'name',None)=='create_slide')}
def test(r):
 a=[json.loads(l)for l in path(r[13]).open('rb')if l.strip()]
 env={'ppt_reader':types.SimpleNamespace(set_slides=lambda v:None)}
 exec(compile(t,'ppt_executor','exec'),env)
 env['PIC_PATH']=str(P(media.name).resolve());pics=0
 new='Create_new_slides'in r[5]
 if new:env['set_ppt'](None);env['create_slide']()
 errors=[];calls=0;matched=0
 for step in a:
  try:
   for n in ast.parse(step['Feasible API sequence'].strip()).body:
    f=n.value
    assert isinstance(n,ast.Expr)and isinstance(f,ast.Call)and isinstance(f.func,ast.Name)
    op=f.func.id
    if op not in allow:errors.append(op);continue
    args=[ast.literal_eval(a)for a in f.args];kw={k.arg:ast.literal_eval(k.value)for k in f.keywords}
    if op=='insert_picture':
     assert len(args)==1 and re.fullmatch('[a-zA-Z_0-9]+',args[0]);pics+=1
    calls+=1
    if new:env[op](*args,**kw)
   if new:
    b=io.BytesIO();env['prs'].save(b);b.seek(0);assert len(Presentation(b).slides)>0;matched+=1
  except Exception as e:errors.append(type(e).__name__)
 return [r[5],'演示交付试跑'if new else '会话预检',f'白名单操作 {calls}，原生缺图占位 {pics if new else 0}，逐轮另存回读 {matched}/{len(a)}，异常或跳过 {len(errors)} 项 {sorted(set(errors))[:4]}','以空白布局调用原操作函数，图片仅按上游默认占位策略处理、未与原生 Office 视觉判分比对。'if new else '缺原始模板，不以空白文件代替。仅核操作参数',new and not pics and matched==len(a)and not errors]
for r in R:
 if not r[5].startswith('PP:'):continue
 with contextlib.redirect_stdout(io.StringIO()):result=test(r)
 print(json.dumps(result),flush=True)
