from grab import *
J=json.loads(P('第三方试卷清单.json').read_bytes());A={r[4]:r for r in tab('1342题项目状态.csv')};K=[r['id'] for r in J['专业预选'][18:]+J['媒体制作预选'][-1:]];D=json.loads(P('rows.json').read_bytes())

base=P('../../ShuMaster').resolve();pack=P('pack9').resolve()
mapping=json.loads((pack/'mapping.json').read_bytes())
cfg=json.loads((pack/'cfg.json').read_bytes())
papers={'trial36':('专业预选','第三方专业试测'),'office8':('办公预选','第三方办公试测'),'dev8':('软件工程预选','第三方工程试测'),'media8':('媒体制作预选','第三方媒体试测')}
def save(p,x):p.write_bytes((json.dumps(x,indent=2,ensure_ascii=False)+'\n').encode())
def hashed(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def relative(p):return os.path.relpath(p,pack).replace('\\','/')
for profile,(name,title)in papers.items():
 rows=J[name]
 def col(field):return [r[field]for r in rows]
 save(base/'forms'/f'{profile}.json',dict(profile=profile,title=title,description='第三方原题，本地适配。依赖本地授权素材与判分环境，已完成两轮实测。',chosen=[mapping.get(i,i[3:])for i in col('id')],labels=col('title'),reasons=col('why'),abilities=col('ability'),origins=col('id')))
common=[pack/x for x in ['av.py','worker.py','virt.py','cfg.json']]
index=dict(python=sys.executable,common={relative(p):hashed(p)for p in common},tasks={})
def package(sub):
 return [p for p in P(sub).rglob('*')if p.is_file()and p.suffix in ('.py','.pyd','.dll') and not set(p.parts)&{'ziglang','Cython','cython','tests','test','__pycache__'}]
extra=package('audio9')+package('vision4')
for k,name in mapping.items():
 d=pack/name;files=[p for p in (d/'input').rglob('*')if p.is_file()];inputs=[relative(p) for p in files]
 if k.startswith('AV:'):
  group='media';files+=[d/'score.py',*(d/'golden').glob('*'),*extra];outputs=['output/enhanced.wav']if (d/'golden/clean.wav').is_file()else ['output/output.mp4']+(['output/cuts.json']if (d/'golden/cuts.json').is_file()else[])
 elif k.startswith('WT:'):
  group='sheet';files+=[d/x for x in ['scorer.py','gold.xlsx','input.xlsx']]+package('formula4');outputs=['answer.xlsx']
 else:
  group='linux'
  files+=[P('linux5')/x for x in ['core.gz','vmlinuz-virt','qemu/qemu-system-x86_64.exe']]
  if name in cfg:
   im,_,outputs=cfg[name];script='eng.py'
  elif k.startswith('SW:'):im='pairB';script='sw.py';outputs=['solution.patch']
  else:im='office7';script='ad.py';outputs=['actions.json']
  files+=[pack/(im+'.gz'),pack/script]
 card=base/'cards'/(name+'.md')
 text='\n'.join(line.rstrip()for line in (d/'prompt.txt').read_text(encoding='utf8').splitlines())
 card.write_bytes(("---\nschema_version: '1.3'\nagent:\n  timeout_sec: 1800.0\n---\nlocal-prompt-sha256: "+hashlib.sha256((text+'\n').encode()).hexdigest()+'\n').encode())
 item=dict(origin=k,group=group,inputs=sorted(inputs),outputs=outputs,files={relative(p):hashed(p)for p in sorted(files)})
 index['tasks'][name]=item
 version=hashlib.sha256(json.dumps([item,index['common'],hashlib.sha256((card.read_text('utf8').split('local-prompt-sha256: ')[0]+text+'\n').encode()).hexdigest(),hashed(base/'scripts/local_trials.py')],sort_keys=True).encode()).hexdigest()
 v=base/'source'/name/'verifier/test_outputs.py'
 v.parent.mkdir(exist_ok=True,parents=True)
 v.write_bytes(f'"""External verifier binding. Executed by scripts/local_trials.py using pinned assets."""\nTASK = {k!r}\nVERSION = {version!r}\n'.encode())
index['dependencies']={}
for g in ['sheet','media','linux']:
 rows=[r for r in index['tasks'].values()if r['group']==g]
 shared=set.intersection(*(set(r['files']) for r in rows))
 index['dependencies'][g]={k:rows[0]['files'][k] for k in sorted(shared) if k.startswith('../')}
 for r in rows:
  for k,v in index['dependencies'][g].items():assert r['files'].pop(k)==v
save(base/'method/local_trials.json',index)
print(len(mapping),len(extra))
