from grab import *
base=P('linux5/sw');base.mkdir(exist_ok=True)
D={k:v for k,v in json.loads(P('rows.json').read_bytes()).items()if k.startswith(('SW:django__','SW:sphinx-doc__','SW:psf__'))}
def loc(k):return base/(k[3:]+'.tar.gz')
def get(k):
 p=loc(k);d=D[k]
 if not p.exists():
  u='https://codeload.github.com/'+d['repo']+'/tar.gz/'+d['base_commit']
  with requests.get(u,stream=True,timeout=120)as r:
   r.raise_for_status()
   with p.with_suffix('.part').open('wb')as f:
    for b in r.iter_content(262144):f.write(b)
  p.with_suffix('.part').replace(p)
 print(k,p.stat().st_size,flush=True)
def wheel(n):
 pkg=n.split('==');urls=requests.get('https://pypi.org/pypi/'+('/'.join(pkg))+'/json',timeout=30).json()['urls']
 x=next(x for x in urls if x['filename'].endswith('none-any.whl'))
 p=base/x['filename']
 if not p.exists():
  b=requests.get(x['url'],timeout=50);b.raise_for_status();assert hashlib.sha256(b.content).hexdigest()==x['digests']['sha256'];p.write_bytes(b.content)
 print(p.name,flush=True)
if __name__=='__main__':
 pkgs='asgiref==3.8.1 sqlparse==0.5.3 pytz==2024.2 docutils==0.17.1 Jinja2==3.0.3 Pygments==2.18.0 snowballstemmer==2.2.0 Babel==2.15.0 alabaster==0.7.16 imagesize==1.4.1 requests==2.32.4 idna==3.10 urllib3==2.4.0 certifi==2025.1.31 charset-normalizer==3.4.1 sphinxcontrib-applehelp==1.0.2 sphinxcontrib-devhelp==1.0.2 sphinxcontrib-htmlhelp==2.0.0 sphinxcontrib-qthelp==1.0.3 sphinxcontrib-serializinghtml==1.1.5 sphinxcontrib-jsmath==1.0.1'.split()
 with cf.ThreadPoolExecutor(6)as pool:
  for t in cf.as_completed([pool.submit(get,k)for k in sorted(D,key=lambda k:not k.endswith(('9711','16877')))]+[pool.submit(wheel,n)for n in pkgs]):
   if t.exception():print(str(t.exception())[:120],flush=True)
