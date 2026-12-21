from source6 import *
from linux5 import Archive,boot
from plus5 import file
import time
A={r[4]:r for r in tab('748题逐题复验.csv')}
def base():
 a=Archive()
 for pkg in ['py3-yaml','yaml','py3-pillow','libjpeg-turbo','libpng','freetype','libwebp','libwebpmux','libwebpdemux','tiff','openjpeg','lcms2','libxcb','libxau','libxdmcp','libsharpyuv','libimagequant','libraqm','harfbuzz','glib','graphite2','fribidi','libxext','libx11','libintl','libffi','libdeflate','xvidcore','zstd-libs','libavif','libdav1d','libaom','rav1e','libyuv','libjxl','libexpat','libxml2','libstdc++','libgcc','libbz2','xz-libs','brotli-libs','libltdl','libgomp','libxrender','libxft','libxpm','libxfixes','libxcb','libxau','libxdmcp','libbsd','libmd','libice','libsm','libuuid','libtiff']:
  try:p=P('linux5')/file(pkg)
  except KeyError:continue
  if not p.exists():continue
  with tarfile.open(p,ignore_zeros=True)as t:
   for e in t:
    if not e.name.startswith(('usr/lib/','lib/'))or '__pycache__' in e.name:continue
    if e.isfile():a.add(e.name,t.extractfile(e).read(),0o100000|e.mode&0o777)
    if e.issym():a.add(e.name,e.linkname.encode(),0o120777)
 a.add('workspace',b'/work/current',0o120777)
 a.add('work/start.py',P('skguest6.py').read_bytes())
 return a
def batch(todo,name):
 a=base();keys={}
 for k,h in todo:
  t='p'+str(len(keys));keys[t]=k;r=A[k];u=r[15];test=path(u).read_bytes()
  repo=re.search(rb'/workspace/([\w.-]+)',test)[1].decode();assert repo not in ('.','..','tests')
  where='work/'+t+'/'
  a.add(where+'tests/'+P(u).name,test)
  dep=path(u.rsplit('/',1)[0]+'/_dependency_utils.py')
  if dep.exists():a.add(where+'tests/_dependency_utils.py',dep.read_bytes())
  count=omit=size=0
  with tarfile.open(root/(h+'.tar.gz'))as z:
   for e in z:
    rel=e.name.partition('/')[2]
    if not rel or e.isdir():continue
    if not e.isfile()or e.size>4000000 or (size>120000000 and e.size>18000)or rel.lower().endswith(('.png','.jpg','.webp','.bmp','.jpeg','.gif','.mp4','.webm','.ttf','.woff','.woff2','.pdf','.zip','.jar','.gz','.parquet','.npy','.mp3','.wasm','.svg','.ico','.mov','.wav','.tiff','.otf','.lock','.bin','.so','.exe','.dll','.min.js','.map')):
     omit+=1;continue
    a.add(where+repo+'/'+rel,z.extractfile(e).read(),0o100000|e.mode&0o777)
    count+=1;size+=e.size
  print(json.dumps([k,name,repo,count,omit,size,h]),flush=True)
 a.add('work/keys',json.dumps(keys).encode())
 boot(a,name,1900,1600)
if __name__=='__main__':
 for cycle in range(2):
  seen=set()
  for f in P('linux5').glob('sk6*.log'):
   for l in f.read_text(errors='ignore').splitlines():
    if l.startswith('BASE '):seen.add(json.loads(l[5:])[0])
  groups=[];batchrows=[];size=0
  for k,url,h,c,*_ in sorted(rows,key=lambda r:r[3]):
   if k in seen or not h or not (root/(h+'.tar.gz')).exists():continue
   if size>=16000 or len(batchrows)>=23:groups.append(batchrows);batchrows=[];size=0
   batchrows.append((k,h));size+=c
  if batchrows:groups.append(batchrows)
  with cf.ThreadPoolExecutor(2)as pool:
   futures=[pool.submit(batch,g,'sk6'+str(cycle)+'_'+str(j))for j,g in enumerate(groups)]
   for fut in futures:
    try:fut.result()
    except Exception as e:print('ERR',str(e)[:250],flush=True)
