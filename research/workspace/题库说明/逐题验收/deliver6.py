from grab import *
import io,zipfile,ast,unicodedata,collections
from xml.etree import ElementTree as ET
sys.path[:0]=['pkg','deps4']
import pymupdf
from PIL import Image
def norm(x):return unicodedata.normalize('NFKC',P(x).name).casefold().rstrip('. ')
def inspect(n,b):
 if not b:return 0
 s=P(n).suffix.lower()
 try:
  if s in ('.docx','.xlsx','.pptx'):
   with zipfile.ZipFile(io.BytesIO(b))as z:
    if sum(x.file_size for x in z.infolist())>300000000:return 0
    def count(name,tags):
     return sum(1 for node in ET.fromstring(z.read(name)).iter()if node.tag.split('}')[-1]in tags and (node.tag.split('}')[-1]not in ('t','v','f')or str(node.text or '').strip()))
    if s=='.docx':return count('word/document.xml',{'t','drawing','pict'})
    if s=='.pptx':return sum(count(q,{'t','pic','graphicFrame'})for q in z.namelist()if re.fullmatch(r'ppt/slides/slide\d+\.xml',q))
    return sum(count(q,{'t','v','f','drawing'})for q in z.namelist()if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',q))
  if s=='.pdf':
   if not b.startswith(b'%PDF-'):return 0
   with pymupdf.open(stream=b,filetype='pdf')as f:
    return sum(bool(p.get_text().strip()or p.get_images()or p.get_drawings())for p in f)
  if s=='.png':
   im=Image.open(io.BytesIO(b));return int(im.format=='PNG'and any(x!=y for x,y in im.convert('RGB').getextrema()))
  if s=='.doc':return int(b.startswith(bytes.fromhex('d0cf11e0a1b11ae1')))
  t=b.decode('utf-8-sig')
  if s=='.py':return len(ast.parse(t).body)
  if s=='.ipynb':return len(json.loads(t)['cells'])
  if s=='.json':return int(bool(json.loads(t)))
  return int(bool(t.strip())and '\x00'not in t)
 except Exception:return 0
def gate(names,provided,inputs):
 if not names or len(set(map(norm,names)))!=len(names):return False
 if collections.Counter(map(norm,names))!=collections.Counter(norm(n)for n,_ in provided):return False
 return all(hashlib.sha256(b).hexdigest()not in inputs and inspect(n,b)>0 for n,b in provided)
if __name__=='__main__':
 D=json.loads(P('rows.json').read_bytes());E=json.loads(P('extras.json').read_bytes())
 for r in tab('748题逐题复验.csv'):
  k=r[4];g=k.startswith('GD:')
  if not g and not k.startswith('WS:'):continue
  d=D[k]if g else json.loads(path(r[14]).read_bytes())
  names=[P(x).name for x in d['deliverable_files'if g else 'output_files']]
  urls=E[k];cut=len(d['reference_files']or [])if g else len(urls)
  inputs={hashlib.sha256(path(u).read_bytes()).hexdigest()for u in urls[:cut]}
  refs=[(P(u).name,path(u).read_bytes())for u in urls[cut:]]
  rub=json.loads(d['rubric_json'])if g else d['rubrics']
  ids=[t['rubric_item_id'] for t in rub]if g else d['rubric_types']
  matches=(len(ids)==len(rub)and (len(set(ids))==len(rub)if g else True))
  assert not gate(names,[],inputs)and not gate(names,[(n,b'')for n in names],inputs)
  if cut:assert not gate(names,[(n,path(urls[0]).read_bytes())for n in names],inputs)
  v=gate(names,refs,inputs)if g else None
  if refs:assert not gate(names,refs+refs[:1],inputs)
  coverage=len(set(x['filename']for x in d['data_manifest'])&set(x['from']for x in d['file_dep_graph']))if not g else sum(t['score']<0 for t in rub)
  print(json.dumps([k,len(names),len(rub),matches,v,cut,coverage,[(n,inspect(n,b))for n,b in refs]]),flush=True)
