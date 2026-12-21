from pathlib import Path as P
import requests,hashlib,concurrent.futures as cf,re
base='https://dl-cdn.alpinelinux.org/alpine/v3.22/'
root=P('linux5');root.mkdir(exist_ok=True)
q='https://qemu.weilnetz.de/w64/qemu-w64-setup-20261218.exe'
def get(url):
 p=root/url.split('/')[-1]
 if not p.exists():
  with requests.get(url,stream=True,timeout=(18,100))as r:
   r.raise_for_status()
   with p.with_suffix(p.suffix+'.part').open('wb')as f:
    for chunk in r.iter_content(524288):f.write(chunk)
   p.with_suffix(p.suffix+'.part').replace(p)
 print(p,p.stat().st_size,flush=True);return p
if __name__=='__main__':
 urls=[q,q+'.sha512','https://www.7-zip.org/a/7z2301-x64.msi',base+'releases/x86_64/netboot/vmlinuz-virt',base+'main/x86_64/APKINDEX.tar.gz',base+'main/x86_64/busybox-static-1.37.0-r24.apk']
 with cf.ThreadPoolExecutor(6)as e:
  for r in cf.as_completed([e.submit(get,u)for u in urls]):
   if r.exception():print(str(r.exception())[:160],flush=True)
