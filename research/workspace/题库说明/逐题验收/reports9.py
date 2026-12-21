from test9 import *
import contextlib,io
def report(profile):
 spec=papers.read(profile)
 with tempfile.TemporaryDirectory(dir='.')as tmp:
  d=P(tmp).resolve()
  shutil.copyfile(papers.path(profile),d/'frozen.json')
  app.a.save(d/'config.json',dict(provider='codex',profile=profile,workers=1))
  for arm in ['on','off']:
   names=['fixture'] if arm=='on' else []
   meta=dict(names=names,count=len(names))
   app.a.save(d/'evidence'/('probe'+arm+'.json'),meta)
   for k in spec['chosen']:
    app.a.save(d/'evidence'/arm/(k+'.json'),dict(**meta,confirmed=[],native_inventory_verified=True,read_paths=[],injected=[]))
    app.a.save(d/'runs'/arm/(k+'.json'),dict(model='offline_fixture_no_model',effort='fixture',prompt_hash='fixture',seconds=1,start=1,end=2,total=1,commands=0,skill_count=len(names),exit_code=0,usage=[dict(input_tokens=1,output_tokens=0,cached_input_tokens=0)]))
    src=P('check9')/k/arm
    if not src.exists():raise ValueError('not ready '+k)
    shutil.copytree(src,d/'verify'/arm/'checks'/k)
    v=app.a.read(src/'score.json')['verifier']
    assert v==app.sha(base/'source'/k/'verifier/test_outputs.py'),k
  with contextlib.redirect_stdout(io.StringIO()):app.report30.build(d)
  r=d/'report'
  html=(r/'index.html').read_text(encoding='utf8')
  assert spec['title'] in html and all(s in html for s in spec['labels'])
  assert '综合卷来自冻结'not in html
  assert len(app.a.read(r/'results.json')['rows'])==len(spec['chosen'])
  print(profile,'OK',len(spec['chosen']),flush=True)
for profile in sys.argv[1:]or list(papers.LOCAL):report(profile)
