from grab import *
base=next(r[14]for r in R if r[5].startswith('TAT:')).rsplit('/',1)[0]
run([base+'/'+s for s in ('tatqa_metric.py','tatqa_utils.py')])
d=json.loads(P('extras.json').read_bytes())
run([u for i,v in d.items() if i.startswith(('GD:','SB:','TB:')) for u in v if not path(u).exists() and len(v)<200])
