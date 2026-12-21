from sk4 import *
import zipfile
s=path(root('SAB')+'README.md').read_text()
u=re.search(r'\[here\]\((https://buckeyemailosu-my.sharepoint.com/[^)]+)',s)[1]
pw=re.search(r'unzip it with password `([^`]+)',s)[1].encode()
p=P('linux5/sab5.zip')
if __name__=='__main__':
 if not p.exists():
  tmp=p.with_suffix('.part');n=tmp.stat().st_size if tmp.exists()else 0
  with requests.get(u+'?download=1',stream=True,timeout=110,headers={'Range':f'bytes={n}-'}if n else {})as r:
   r.raise_for_status();print(r.status_code,flush=True)
   with tmp.open('ab'if r.status_code==206 else 'wb')as f:
    for j,b in enumerate(r.iter_content(1048576)):
     f.write(b)
     if j%100==0:print(f.tell(),flush=True)
  assert zipfile.is_zipfile(tmp);tmp.replace(p)
 z=zipfile.ZipFile(p);print(len(z.namelist()),z.namelist()[:4])
