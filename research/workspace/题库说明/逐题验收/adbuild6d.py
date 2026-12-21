from pathlib import Path as P
s=P('ad6c.py').read_text().replace("data=yaml.safe_load(yaml.dump(load('environment.yaml'),default_flow_style=False).format(**defaults))","""def fill(v):
  if isinstance(v,str):return v.format(**defaults)
  if isinstance(v,list):return [fill(x) for x in v]
  if isinstance(v,dict):return {k:fill(x) for k,x in v.items()}
  return v
 data=fill(load('environment.yaml'))""").replace("'ad6c',900","'ad6d',900")
P('ad6d.py').write_text(s)
