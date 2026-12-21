from plus5 import *
import requests,hashlib
def packages(names):
 for n in names.split():
  if n in index:add(n)
 return need-orig
def dl(n):
 if not (root/file(n)).exists():get(base+('main' if n in main else 'community')+'/x86_64/'+file(n))
 verify(n)
def wheel(name,version):
 d=requests.get(f'https://pypi.org/pypi/{name}/{version}/json',timeout=35).json()
 item=next(x for x in d['urls']if 'py3-none-any.whl'in x['filename'])
 b=requests.get(item['url'],timeout=45).content;assert hashlib.sha256(b).hexdigest()==item['digests']['sha256']
 (root/'sw'/item['filename']).write_bytes(b)
if __name__=='__main__':
 L=packages('py3-pydantic py3-pydantic-core py3-email-validator py3-typing-extensions py3-deepdiff py3-cryptography py3-matplotlib py3-seaborn py3-pytz py3-python-dateutil py3-faker py3-rich py3-typing-inspection py3-pypdf')
 print(len(L),sum(int(index[n]['S'])for n in L),flush=True)
 with cf.ThreadPoolExecutor(6)as pool:
  for fut in cf.as_completed([pool.submit(dl,n)for n in L]):
   if fut.exception():print(str(fut.exception())[:120],flush=True)
 wheel('docstring-parser','0.16')
 print('ok')
