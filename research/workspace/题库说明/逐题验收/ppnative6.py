from safe5 import *
app=launch('pptx');assert 'kingsoft'in app.Path.lower()
keep=app.Presentations.Open(str(root/'probe.pptx'),True,False,False)
try:
 for k,*_,f in map(json.loads,P('pp6b.log').read_text().splitlines()):
  p=P(f).resolve();v=safe(p.read_bytes())
  if not v or v[2]:res='隔离'
  else:
   try:res=probe(app,'pptx',p,k)
   except Exception as e:res=type(e).__name__
  print(json.dumps([k,res]),flush=True)
finally:
 keep.Close()
 if app.Presentations.Count==0:app.Quit()
