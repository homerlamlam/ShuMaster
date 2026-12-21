from pathlib import Path as P
s=P('ppt4.py').read_text(encoding='utf-8-sig').replace(' return [r[5]',""" if new:env['prs'].save(str(P('office5')/(hashlib.sha256(r[5].encode()).hexdigest()[:15]+'.pptx')))
 return [r[5]""")
exec(s)
from native5 import probe,launch,guard
with open('office5/pp.jsonl','w')as f:
 app=launch('pptx');assert 'kingsoft'in app.Path.lower()
 try:
  keep=app.Presentations.Open(str(P('office5/probe.pptx').resolve()),True,False,False)
  for r in R:
   k=r[5]
   if not k.startswith('PP:')or 'Create_new_slides'not in k:continue
   p=P('office5')/(hashlib.sha256(k.encode()).hexdigest()[:15]+'.pptx')
   try:
    assert not guard(p.read_bytes())
    d=probe(app,'pptx',p.resolve(),k)
   except Exception as e:d={'err':str(e)[:90]}
   print(json.dumps([k,d]),file=f,flush=True)
  keep.Close()
 finally:
  if app.Presentations.Count==0:app.Quit()
