from grab import *
for name in ['ameddserM/agentic_vbench_assembly','ameddserM/agentic_vbench_sequencing','philo-labs/agentic-vbench-pro']:
 try:
  u='https://huggingface.co/api/datasets/'+name
  r=requests.get(u,timeout=24)
  if r.ok:P('project6/'+name.split('/')[-1]+'.json').write_bytes(r.content)
  print(json.dumps([name,r.status_code,r.json().get('sha')if r.ok else None]),flush=True)
 except Exception as e:print(json.dumps([name,type(e).__name__]),flush=True)
