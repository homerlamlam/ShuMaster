from pathlib import Path as P
s=P('ppt4.py').read_text(encoding='utf-8-sig').split('for r in R:')[0]
s=s.replace("if new:env['set_ppt'](None);env['create_slide']()", """j=int(r[5].split('_')[-1]);kind='short'if new else 'long'
 labels=path(root('PP')+'test/'+kind+'/api_labels.txt').read_text().strip().split('\\n\\n')[j].splitlines()
 assert labels==[step['Feasible API sequence'] for step in a]
 instructions=path(root('PP')+'test/'+kind+'/instructions.txt').read_text().strip().split('\\n\\n')[j].splitlines()
 if new:env['set_ppt'](None);env['create_slide']()
 else:env['set_ppt'](io.BytesIO(path(root('PP')+f'long_slides/{j}.pptx').read_bytes()))
 base=io.BytesIO();env['prs'].save(base);positives=negatives=0;new=True""").replace('for step in a:', 'for idx,step in enumerate(a):')
s=s.replace('pics+=1','pics+=int(args[0] not in ("none","hat"))').replace("matched+=1","""matched+=1
    positives+=score(io.BytesIO(b.getvalue()),io.BytesIO(b.getvalue()),instructions[idx])[0]
    negatives+=score(io.BytesIO(b.getvalue()),io.BytesIO(base.getvalue()),instructions[idx])[0]
    base=b""")
s=s.split(' return [r[5]')[0]+""" out=P('office5')/('adjust6-'+kind+str(j)+'.pptx')
 env['prs'].save(out)
 return [r[5],len(a),matched,positives,negatives,pics,errors,str(out)]
"""
s=s.replace('if op not in allow:', '''if op in ('set_left','set_right','set_top','set_bottom'):continue
    if kind=='long'and op=='choose_title':env['choose_textbox'](0);continue
    if op not in allow:''')
exec(s)
shutil.copyfile(path(root('PP')+'test/pics/hat.png'),P(media.name)/'hat.png')
def load(file,h):
 b=path(root('PP')+'src/'+file+'.py').read_text();assert hashlib.sha256(b.encode()).hexdigest()==h
 m=ast.parse(b)
 if file=='evaluate':m.body=[n for n in m.body if getattr(n,'name','')=='calc_acc']
 else:m.body=[n for n in m.body if not(isinstance(n,ast.ImportFrom)and (n.level or n.module in ['src','tqdm']))and not(isinstance(n,ast.FunctionDef)and n.name in ['get_content','get_content_by_instructions'])]
 assert not any(isinstance(n,ast.Call)and ast.unparse(n.func)in ('eval','exec','open')for n in ast.walk(m))
 module=types.ModuleType(file);module.__dict__.update(Presentation=Presentation,ppt_reader=globals().get('reader'),pptx_check=globals().get('checker'))
 exec(compile(m,file,'exec'),module.__dict__);return module
reader=load('ppt_reader','242f5392341ffa91917d6f1fba2db982f46f793516a2d73ceb6781632ee56bd2')
checker=load('pptx_check','87fac32bd8a5091e3b9959263dbb09378ac86bdd52902c52a802c94fbb6af1f4')
score=load('evaluate','e4ff0bc429e18ff7fa4870de2dcf1776cd722682a2c2730f692499c15aa2c534').calc_acc
for r in R:
 if not r[5].startswith('PP:'):continue
 with contextlib.redirect_stdout(io.StringIO()):res=test(r)
 print(json.dumps(res),flush=True)
