from plus5 import *
for n in 'nodejs gcc musl-dev sqlite py3-pypdf py3-gitpython py3-numpy-tests py3-gitdb2 py3-smmap2 unzip tar make'.split():add(n)
extras=need-orig
if __name__=='__main__':
 def dl(n):
  if not (root/file(n)).exists():get(base+('main' if n in main else 'community')+'/x86_64/'+file(n))
  verify(n)
 with cf.ThreadPoolExecutor(6)as pool:
  for fut in cf.as_completed([pool.submit(dl,n)for n in extras]):
   if fut.exception():print(str(fut.exception())[:140],flush=True)
 import requests,base64,hashlib
 for v in ['0.170.0']:
  d=requests.get('https://registry.npmjs.org/three/'+v,timeout=30).json()['dist']
  b=requests.get(d['tarball'],timeout=60).content
  assert d['integrity']=='sha512-'+base64.b64encode(hashlib.sha512(b).digest()).decode()
  (root/('three'+v+'.tgz')).write_bytes(b)
 print('ok')
