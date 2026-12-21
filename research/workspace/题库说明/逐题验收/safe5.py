from native5 import *
def safe(b):
 with zipfile.ZipFile(io.BytesIO(b))as z:
  patched={};nested=0;removed=0
  for n in z.namelist():
   if '/embeddings/'in n and not n.endswith('/'):
    if not n.endswith('.xlsx')or guard(z.read(n)):return None
    nested+=1
   if re.search(r'vbaProject|activeX|externalLinks|connections.xml|queryTables',n,re.I):return None
   if n.endswith('.rels'):
    t=ET.fromstring(z.read(n))
    for a in list(t):
     if a.get('TargetMode')!='External':continue
     kind=a.get('Type','').split('/')[-1]
     if kind=='attachedTemplate':
      t.remove(a);removed+=1
      patched[n]=ET.tostring(t,encoding='utf-8',xml_declaration=True)
     elif kind!='hyperlink':return None
  if removed:
   f=io.BytesIO()
   with zipfile.ZipFile(f,'w')as dst:
    for info in z.infolist():dst.writestr(info,patched.get(info.filename,z.read(info)))
   b=f.getvalue()
  return b,nested,removed
if __name__=='__main__':
 with open(root/'review.jsonl','w')as out:
  for k in ['docx','pptx']:
   app=None
   for key,field,s,b in jobs():
    if k!=s or not guard(b):continue
    res=safe(b)
    if not res:continue
    b,nest,rem=res
    try:
     if app is None:
      app=launch(k);assert 'kingsoft'in app.Path.lower()
      if k=='docx':hold=app.Documents.Add()
     with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True)as tmp:
      p=P(tmp)/('input.'+k);p.write_bytes(b)
      result=probe(app,k,p,key)
      result.update(embedded=nest,removed_template=rem)
      print(json.dumps([key,field,'ok',result]),file=out,flush=True)
    except Exception as e:print(key,type(e).__name__,flush=True)
   if app is not None:
    if k=='docx':
     with contextlib.suppress(Exception):hold.Close(False)
    with contextlib.suppress(Exception):app.Quit()
