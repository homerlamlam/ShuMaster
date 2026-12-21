from grab import *
from office_com5 import launch,root
import zipfile,io,shutil,tempfile,contextlib,traceback
from xml.etree import ElementTree as ET
A=tab('1180题运行记录.csv');E=json.loads(P('extras.json').read_bytes());D=json.loads(P('rows.json').read_bytes())
z=zipfile.ZipFile(next(P('../选题实证/上游快照').glob('WordEval*.zip')))
words={d['case_id']:(s.rsplit('/',1)[0]+'/',d)for s in z.namelist()if s.endswith('oracle.jsonl')for d in map(json.loads,z.open(s))}
def jobs():
 for r in A:
  key=r[4];k,i=key.split(':',1)
  if k=='WE':
   base,d=words[i]
   for field in ('input_document','reference_document'):yield key,field,'docx',z.read(base+d[field])
  if k=='WT':
   for field in ('file_path','gt_filepath'):yield key,field,'xlsx',path(r[14].split('/data/')[0]+'/'+D[key][field]).read_bytes()
  if k in ('GD','WS')and r[7]=='保留待适配':
   for j,u in enumerate(E.get(key,[])):
    suffix=P(u).suffix.lower()[1:]
    if suffix not in ('docx','xlsx','pptx'):continue
    p=path(u);fixed=P('normalized')/(p.stem+'.docx')
    yield key,('交付'if k=='GD'and j>=len(D[key]['reference_files']or [])else'输入')+str(j),suffix,(fixed if fixed.exists()else p).read_bytes()
def guard(b):
 with zipfile.ZipFile(io.BytesIO(b))as f:
  for s in f.namelist():
   if re.search(r'vbaProject|activeX|externalLinks|connections.xml|/embeddings/|queryTables',s,re.I):return '包含活动内容或外部数据'
   if s.endswith('.rels'):
    for a in ET.fromstring(f.read(s)):
     if a.get('TargetMode')=='External'and not a.get('Type','').endswith('/hyperlink'):return '有外部引用'
  if 'xl/workbook.xml'in f.namelist():
   for s in f.namelist():
    if s.startswith('xl/worksheets/')and s.endswith('.xml')and re.search(rb'(?i)(WEBSERVICE\(|DDE\(|RTD\(|CALL\(|REGISTER.ID\()',f.read(s)):return '外部公式'
def sha(x):return hashlib.sha256(str(x).encode()).hexdigest()[:20]
def probe(app,k,p,key):
 doc=None
 try:
  if k=='docx':
   doc=app.Documents.Open(str(p),False,True,False)
   txt=doc.Content.Text
   m=[doc.ComputeStatistics(2),doc.Paragraphs.Count,doc.Tables.Count,doc.Shapes.Count,doc.InlineShapes.Count]
   if key.startswith('WE:'):
    for j in range(1,min(doc.Paragraphs.Count,12)+1):
     a=doc.Paragraphs(j);m.append([a.Alignment,a.Range.Font.Bold,a.Range.Font.Size,a.Range.ListFormat.ListLevelNumber])
   return dict(size=len(txt),pages=m[0],text=sha(txt),layout=sha(m))
  if k=='xlsx':
   doc=app.Workbooks.Open(str(p),0,True);app.Calculate()
   data=[];cells=0
   for n in range(1,doc.Worksheets.Count+1):
    a=doc.Worksheets(n);rg=a.UsedRange
    cells+=rg.Rows.Count*rg.Columns.Count
    data.append([a.Name,rg.Rows.Count,rg.Columns.Count,sha(a.Range('A1:J20').Value)])
   return dict(sheets=len(data),used=cells,layout=sha(data))
  doc=app.Presentations.Open(str(p),True,False,False)
  slides=[doc.Slides(n).Shapes.Count for n in range(1,doc.Slides.Count+1)]
  return dict(slides=len(slides),shapes=sum(slides),layout=sha(slides))
 finally:
  if doc is not None:
   with contextlib.suppress(Exception):
    if k=='pptx':doc.Close()
    else:doc.Close(False)
def run(k):
 log=root/(k+'.jsonl')
 done={(x[0],x[1])for x in map(json.loads,log.open()) if x[2]=='ok'}if log.exists()else set()
 app=None
 with log.open('a')as out:
  for key,field,suffix,b in jobs():
   if k!=suffix or (key,field)in done:continue
   print(key,field,flush=True)
   try:
    reason=guard(b)
    if reason:continue
    else:
     with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True)as tmp:
      p=P(tmp)/('input.'+k);p.write_bytes(b)
      if app is None:
       app=launch(k);assert 'kingsoft'in app.Path.lower()
       if k=='docx':hold=app.Documents.Add()
      row=[key,field,'ok',probe(app,k,p,key)]
   except Exception as e:
    row=[key,field,'error',type(e).__name__+' '+str(e)[:85]]
    if app and k=='docx':
     with contextlib.suppress(Exception):hold.Close(False)
    if app:
     with contextlib.suppress(Exception):app.Quit()
    app=None
   print(json.dumps(row),file=out,flush=True)
  if app and k=='docx':
   with contextlib.suppress(Exception):hold.Close(False)
  if app:
   with contextlib.suppress(Exception):app.Quit()
if __name__=='__main__':
 for k in sys.argv[1:]:run(k)
