from media5 import *
def fetch(name):
 r=requests.get('https://huggingface.co/api/datasets/ameddserM/agentic_vbench_'+name,timeout=35)
 print(name,r.status_code,flush=True)
 if r.ok:
  obj=r.json();print(obj.get('gated'),obj.get('sha'),len(obj.get('siblings',[])),[x['rfilename']for x in obj['siblings'][:6]],flush=True)
  P('linux5/'+name+'.json').write_bytes(r.content)
for name in ['assembly','sequencing','video_repair']:fetch(name)
