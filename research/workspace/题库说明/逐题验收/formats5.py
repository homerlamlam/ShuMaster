from native5 import *
import pymupdf,wave
from PIL import Image
def grid(b):
 with zipfile.ZipFile(io.BytesIO(b))as t:
  root=ET.fromstring(t.read('word/charts/chart1.xml'))
  return [(a.find('{*}axId').get('val'),a.find('{*}minorGridlines')is not None)for a in root.findall('.//{*}valAx')]
def check(b,s):
 if s=='.pdf':
  with pymupdf.open(stream=b,filetype='pdf')as f:
   assert not f.needs_pass and len(f)>0
   for page in f:
    m=240/max(page.rect.width,page.rect.height);pix=page.get_pixmap(matrix=pymupdf.Matrix(m,m),colorspace=pymupdf.csGRAY)
    assert len(pix.samples)>0
   return len(f)
 if s in ('.png','.jpg','.webp','.psd'):
  with Image.open(io.BytesIO(b))as im:im.load();return im.size
 if s=='.wav':
  with wave.open(io.BytesIO(b))as w:return w.getnframes()
 if s in ('.docx','.xlsx','.pptx','.zip'):
  with zipfile.ZipFile(io.BytesIO(b))as f:
   assert sum(i.file_size for i in f.infolist())<600000000 and not f.testzip()
   return len(f.namelist())
 if s in ('.doc','.ppt','.xls'):return 'OLE文件头'if b.startswith(bytes.fromhex('D0CF11E0'))else '待判类型'
 assert len(b)>0
 return len(b)
if __name__=='__main__':
 base,d=words['case-atomic-42922114a9a3']
 a,b=[grid(z.read(base+d[f]))for f in ('input_document','reference_document')]
 assert a!=b and b[0][1] and not a[0][1]
 print(json.dumps(['WE:case-atomic-42922114a9a3',a,b]),flush=True)
 for r in A:
  k=r[4]
  if not k.startswith(('GD:','WS:'))or r[7]!='保留待适配':continue
  out=[]
  for u in E.get(k,[]):
   s=P(u).suffix.lower()
   try:v=check(path(u).read_bytes(),s);out.append([s,True,v])
   except Exception as e:out.append([s,False,type(e).__name__])
  print(json.dumps([k,out]),flush=True)
