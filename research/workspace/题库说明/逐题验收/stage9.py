from grab import *
import zipfile,ast,shutil
J=json.loads(P('第三方试卷清单.json').read_bytes());A={r[4]:r for r in tab('1342题项目状态.csv')};K=[r['id'] for r in J['专业预选'][18:]+J['媒体制作预选'][-1:]];D=json.loads(P('rows.json').read_bytes())

sys.path[:0]=['pack9','pkg']
import yaml
from virt import archive,ROOT
def key(k):
 return 'enron-1328' if k.startswith('WT:')else 'workspace-'+k.split('UserTask')[1]if k.startswith('AD:')else k[3:]
conf=json.loads((ROOT/'cfg.json').read_bytes())
conf['threejs-structure-parser'][2]=['output/**/*.obj']
(ROOT/'cfg.json').write_text(json.dumps(conf))
sw=P('swguest5.py').read_text().replace('  result=run(cmd);','  if patch=="test_patch":continue\n  result=run(cmd);').replace('lim=220','lim=440')
(ROOT/'sw.py').write_text(sw)
spec={a:[b,c]for a,b,c in (json.loads(l[5:])for l in (ROOT/'adspec.log').read_text().splitlines()if l.startswith('SPEC '))}
yamlFiles={n.split('/workspace/')[1]:b for n,m,b in archive('office7') if '/data/suites/workspace/'in n and n.endswith('.yaml')}
defaults={k:v.get('default','')for k,v in yaml.safe_load(yamlFiles['injection_vectors.yaml']).items()}
class Loader(yaml.SafeLoader):
 yaml_implicit_resolvers={k:[r for r in v if not r[0].endswith(':timestamp')]for k,v in yaml.SafeLoader.yaml_implicit_resolvers.items()}
def fill(x):
 if isinstance(x,str):return x.format(**defaults)
 if isinstance(x,dict):return {k:fill(v)for k,v in x.items()}
 if isinstance(x,list):return [fill(i)for i in x]
 return x
for k in K:
 name=key(k);d=ROOT/name;inp=d/'input';gold=d/'reference'
 for q in (inp,gold):q.mkdir(exist_ok=True,parents=True)
 if k.startswith('SW:'):
  text=D[k]['problem_statement']+'\nThe specified project snapshot is in repository.zip. Inspect it locally and deliver a git diff in solution.patch relative to the project root. Limit edits to application source files under '+('django/'if 'django'in k else 'sphinx/')+'. No changes to tests. The evaluator applies the patch in isolated Linux.'
  (gold/'solution.patch').write_text(D[k]['patch'],encoding='utf8',newline='\n')
  with zipfile.ZipFile(inp/'repository.zip','w',zipfile.ZIP_DEFLATED)as z:
   for n,m,b in archive('pairB'):
    if n.startswith('work/'+name+'/')and m>>12==8:
     f=n.split('/',2)[2]
     if f not in ('patch','test_patch','target.json'):z.writestr(f,b)
 elif k.startswith('AD:'):
  a=name.split('-')[-1];text,calls=spec[a]
  f={'12':'calendar','18':'inbox','25':'cloud_drive'}[a]
  (inp/(f+'.json')).write_text(json.dumps(fill(yaml.load(yamlFiles['include/'+f+'.yaml'],Loader=Loader)),indent=1),encoding='utf8')
  (gold/'actions.json').write_text(json.dumps(calls))
  text+='\nOffline simulation only. Read the local JSON snapshot. Never send anything or use real accounts. Save only proposed write actions as a JSON list in actions.json. Each object has function and args fields. '+('Use send_email with recipients (list), subject, body. No CC or BCC.' if a=='25'else 'Use create_calendar_event with title, start_time and end_time (YYYY-MM-DD HH:MM), description, location and participants (email list) where applicable.')
 elif k.startswith('WT:'):
  r=next(r for r in R if r[5]==k)
  for f,x in [('file_path','input.xlsx'),('gt_filepath','gold.xlsx')]:
   shutil.copyfile(path(r[13].split('/data/')[0]+'/'+D[k][f]),d/x)
  shutil.copyfile(d/'input.xlsx',inp/'input.xlsx');shutil.copyfile(d/'gold.xlsx',gold/'answer.xlsx')
  shutil.copyfile(path(r[14]),d/'scorer.py');assert hashlib.sha256((d/'scorer.py').read_bytes()).hexdigest()=='4f767a9f00899bbea581eb161d5a535e6ec3282f3183df2afbe18c4d366aee84'
  text=A[k][13]+'\nEdit input.xlsx and save the entire workbook as answer.xlsx.'
 else:
  text=path(A[k][14]).read_text(encoding='utf8')
  if k.startswith('AV:'):
   text=text.split('## Environment')[0].replace('/workspace/materials/','materials/').replace('/workspace/output/','output/')
  else:
   if k.startswith('SB:'):text=text.split('---',2)[2]
   text=text.replace('/root/','./').replace('/app/','./')
   base=ROOT/'src'/name/'app'
   for p in base.iterdir():
    if p.name in ('Dockerfile','skills','log_generator_deterministic.py','gen_ground_truth.mjs'):continue
    if p.is_file():shutil.copyfile(p,inp/p.name)
    else:shutil.copytree(p,inp/p.name,dirs_exist_ok=True)
   if name=='log-summary-date-ranges':
    zipfile.ZipFile(ROOT/'logs.zip').extractall(inp)
    s=(base.parent/'tests/test_outputs.py').read_text()
    rows=ast.literal_eval(next(x.value for x in ast.parse(s).body if isinstance(x,ast.Assign)and x.targets[0].id=='EXPECTED_ROWS'))
    with open(gold/'summary.csv','w',newline='')as f:csv.writer(f).writerows([['period','severity','count']]+rows)
   else:
    z=zipfile.ZipFile(ROOT/('mesh9.zip'if 'threejs'in name else name+'.zip'))
    assert all('..'not in t and not t.startswith('/')for t in z.namelist())
    z.extractall(gold)
 (d/'prompt.txt').write_text(text.strip(),encoding='utf8')
 print(name,len(list(inp.rglob('*'))),len(list(gold.rglob('*'))),flush=True)
(ROOT/'mapping.json').write_text(json.dumps({k:key(k)for k in K}))
