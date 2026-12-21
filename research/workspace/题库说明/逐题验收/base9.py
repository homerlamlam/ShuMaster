from sb4 import *
keys=json.loads((app/'forms/trial18.json').read_bytes())['chosen']
with cf.ThreadPoolExecutor(2)as pool:
 for row in pool.map(check,[('SB:'+k,arm)for k in keys for arm in ('off','on')]):print(json.dumps(row),flush=True)
