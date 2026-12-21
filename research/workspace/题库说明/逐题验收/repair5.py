from media5 import *
import zipfile,io
obj=json.loads(P('linux5/video_repair.json').read_bytes())
def probe(pair):
 k,u=pair
 try:
  url=re.search('MATERIALS_URL = "([^"]+)',path(u).read_text())[1].replace('/main/','/'+obj['sha']+'/')
  assert url.startswith('https://huggingface.co/datasets/ameddserM/agentic_vbench_video_repair/')
  with requests.get(url,headers={'Range':'bytes=-65536'},timeout=35,stream=True)as r:
   if r.status_code!=206:return [k,r.status_code]
   z=zipfile.ZipFile(io.BytesIO(r.content))
   return [k,r.status_code,len(z.namelist()),sum(n.startswith('golden/') and not n.endswith('/')for n in z.namelist()),r.headers.get('Content-Range')]
 except Exception as e:return [k,type(e).__name__]
with cf.ThreadPoolExecutor(3)as pool:
 for x in pool.map(probe,[x for x in manifests().items()if 'vbench_repair/'in x[1]]):print(json.dumps(x),flush=True)
