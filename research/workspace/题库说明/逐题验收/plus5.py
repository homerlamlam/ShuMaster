from apk5 import *
main=set(index)
t=tarfile.open(root/'community.tar.gz',ignore_zeros=True).extractfile('APKINDEX').read().decode()
ext=[dict(x.split(':',1)for x in s.splitlines()if ':'in x)for s in t.split('\n\n')if 'P:'in s]
for x in ext:index.setdefault(x['P'],x)
for k,d in index.items():
 for s in d.get('p','').split():providers.setdefault(s.split('=')[0],k)
orig=need.copy()
for n in 'py3-numpy py3-pandas py3-scipy py3-pillow py3-yaml py3-openpyxl py3-setuptools py3-markupsafe py3-requests py3-dateutil py3-networkx py3-graphviz py3-httpx py3-rdflib py3-unidiff py3-lxml py3-chardet grep gawk findutils'.split():
 if n in index:add(n)
extras=need-orig
if __name__=='__main__':
 print(len(extras),sum(int(index[n]['S'])for n in extras),flush=True)
 def download(n):
  if not (root/file(n)).exists():get(base+('main' if n in main else 'community')+'/x86_64/'+file(n))
  verify(n)
 with cf.ThreadPoolExecutor(8)as pool:
  for t in cf.as_completed([pool.submit(download,n)for n in extras]):
   if t.exception():print(str(t.exception())[:150])
