from sk4 import *
u=next(r[13]for r in R if r[5].startswith('CM:')).split('/preview/')[0]+'/dataset-iclr.tar.gz'
if __name__=='__main__':
 run([root('CM')+'README.md',root('TP')+'database/README.md'])
 p=path(u)
 if not p.exists():
  t=p.with_suffix('.partial')
  with requests.get(u.replace('/blob/','/resolve/'),stream=True,timeout=80) as r:
   print(r.status_code,r.headers.get('content-length'),flush=True);r.raise_for_status()
   with t.open('wb')as f:
    for b in r.iter_content(1024*1024):
     f.write(b)
     if f.tell()>4*1024**3:raise ValueError('size')
  import tarfile
  assert tarfile.is_tarfile(t);t.replace(p)
 print(p.stat().st_size,flush=True)
