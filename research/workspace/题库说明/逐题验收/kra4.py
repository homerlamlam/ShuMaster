from sk4 import *
D=json.loads(P('rows.json').read_bytes())
def urls(k):
 prefix='data/'+k[4:].split('-')[0]+'/input/'
 import fnmatch
 out=[]
 for s in D[k]['data_sources']:
  matches=[q for q in tree['KRA'][1] if q.startswith(prefix)and fnmatch.fnmatchcase(q,'*/'+s)]
  out.extend(root('KRA')+s for s in (matches or [prefix+s]))
 return out
if __name__=='__main__':
 from small import run
 run([u for k in D if k.startswith('KRA:')for u in urls(k)if u.split("/",7)[-1]in tree["KRA"][1]])
