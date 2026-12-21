import requests,re,concurrent.futures as cf
urls=['https://qemu.weilnetz.de/w64/','https://www.7-zip.org/download.html','https://download.documentfoundation.org/libreoffice/stable/','https://dl-cdn.alpinelinux.org/alpine/v3.22/main/x86_64/','https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/x86_64/netboot/']
def inspect(u):
 try:
  r=requests.get(u,timeout=25);print(u,r.status_code,[s for s in re.findall('href="([^"]+)"',r.text)if re.search('setup-.*exe$|x64.msi|^[0-9.]+/$|^python3-[0-9]|^busybox-static-|^vmlinuz',s)][-6:],flush=True)
 except Exception as e:print(str(e)[:90])
with cf.ThreadPoolExecutor(6)as pool:list(pool.map(inspect,urls))
