from safe5 import *
import pymupdf
from PIL import Image,ImageChops
def render(app,b,p):
 d=None
 try:
  p.write_bytes(b);d=app.Documents.Open(str(p),False,True,False)
  pdf=str(p.with_suffix('.pdf'))
  d.ExportAsFixedFormat(pdf,17)
  with pymupdf.open(pdf)as f:
   pages=[]
   for page in f:
    pix=page.get_pixmap(matrix=pymupdf.Matrix(0.75,0.75),colorspace=pymupdf.csGRAY)
    pages.append(Image.frombytes('L',(pix.width,pix.height),pix.samples))
   return pages
 finally:
  if d is not None:
   with contextlib.suppress(Exception):d.Close(False)
def diff(a,b):
 if len(a)!=len(b):return 1.
 n=total=0
 for x,y in zip(a,b):
  if x.size!=y.size:return 1.
  n+=sum(ImageChops.difference(x,y).histogram()[12:]);total+=x.width*x.height
 return round(n/total,8)
if __name__=='__main__':
 app=launch('docx');hold=app.Documents.Add()
 try:
  with open(root/'wepdf.jsonl','w')as out:
   for r in A:
    k=r[4]
    if not k.startswith('WE:'):continue
    base,d=words[k[3:]]
    try:
     with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True)as tmp:
      pages=[]
      for j,f in enumerate(['input_document','reference_document','reference_document']):
       b=z.read(base+d[f]);clean=safe(b)if guard(b)else(b,0,0)
       if not clean:raise ValueError('external reference')
       pages.append(render(app,clean[0],P(tmp)/(str(j)+'.docx')))
      a,b,c=pages;row=[k,len(a),len(b),diff(a,b),diff(b,c)]
    except Exception as e:row=[k,None,type(e).__name__,str(e)[:120]]
    print(json.dumps(row),file=out,flush=True)
    if row[1]is None and not P(root/'wepdf.jsonl').stat().st_size>280:print(str(row),flush=True)
 finally:
  with contextlib.suppress(Exception):hold.Close(False)
  with contextlib.suppress(Exception):app.Quit()
