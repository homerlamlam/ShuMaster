from grab import *
d=json.loads(P('extras.json').read_bytes())
run(d['WS:en/8'])
run([s for i,v in d.items()if i.startswith('WS:') for s in v if not path(s).exists() and len(v)<200])
