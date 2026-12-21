from media5 import *
import io,zipfile
obj=json.loads(P('linux5/video_repair.json').read_bytes())
def check(pair):
 k,u=pair
 try:
  url=re.search('MATERIALS_URL = "([^"]+)',path(u).read_text())[1].replace('/main/','/'+obj['sha']+'/')
  assert url.startswith('https://huggingface.co/datasets/ameddserM/agentic_vbench_video_repair/')
  p=path(url)
  if not p.exists():
   r=requests.get(url,timeout=55);r.raise_for_status();assert zipfile.is_zipfile(io.BytesIO(r.content));p.write_bytes(r.content)
  z=zipfile.ZipFile(p);assert sum(i.file_size for i in z.infolist())<700000000 and z.testzip()is None
  return [k,str(p),hashlib.sha256(p.read_bytes()).hexdigest(),z.namelist()]
 except Exception as e:return [k,type(e).__name__]
with cf.ThreadPoolExecutor(3)as pool:
 for x in pool.map(check,[x for x in manifests().items()if 'vbench_repair/'in x[1]]):print(json.dumps(x),flush=True)
