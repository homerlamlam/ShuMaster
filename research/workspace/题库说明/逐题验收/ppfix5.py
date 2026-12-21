from safe5 import *
app=launch('pptx');assert 'kingsoft'in app.Path.lower()
keep=app.Presentations.Open(str(root/'probe.pptx'),True,False,False)
try:
 with (root/'ppfix.jsonl').open('w')as out:
  for k,d in map(json.loads,(root/'pp.jsonl').read_text().splitlines()):
   if 'err'not in d:continue
   p=root/(hashlib.sha256(k.encode()).hexdigest()[:15]+'.pptx')
   b,n,m=safe(p.read_bytes());assert n and not m
   print(json.dumps([k,probe(app,'pptx',p,k)]),file=out,flush=True)
finally:
 keep.Close()
 if app.Presentations.Count==0:app.Quit()
s=P('av5.py').read_text(encoding='utf-8-sig').replace(" if not k.startswith(('AV:','FV:'))"," if not k.startswith(('AV:openttgames','AV:minecraft'))").replace('timeout=45','timeout=210').replace(" if run:"," if run:\n  os.environ['SOLUTION_PATH']='/workspace/output/solution.json'").replace("boot(a,'media'","boot(a,'retryMedia'")
P('avretry5.py').write_text(s,encoding='utf8')
