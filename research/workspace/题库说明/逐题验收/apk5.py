from qget import *
import tarfile,io,gzip,zlib,base64
def entries():
 t=tarfile.open(root/'APKINDEX.tar.gz',ignore_zeros=True).extractfile('APKINDEX').read().decode()
 return [dict(x.split(':',1)for x in s.splitlines()if ':'in x)for s in t.split('\n\n')if 'P:'in s]
index={x['P']:x for x in entries()}
providers={s.split('=')[0]:k for k,d in index.items()for s in d.get('p','').split()}
need=set()
def add(n):
 if n in need or n.startswith(('!','/')):return
 if n not in index:n=providers[n]
 if n in need:return
 need.add(n)
 for x in index[n].get('D','').split():add(re.split('[~=<>]',x)[0])
for name in 'busybox-static python3 py3-pytest bash git patch coreutils diffutils'.split():add(name)
def file(n):return n+'-'+index[n]['V']+'.apk'
def verify(n):
 p=root/file(n);data=p.read_bytes();a=zlib.decompressobj(31);a.decompress(data);ctrl=a.unused_data;b=zlib.decompressobj(31);info=b.decompress(ctrl);payload=b.unused_data
 assert base64.b64encode(hashlib.sha1(ctrl[:len(ctrl)-len(payload)]).digest()).decode()==index[n]['C'][2:],n
 assert hashlib.sha256(payload).hexdigest().encode() in info,n
if __name__=='__main__':
 def download(n):get(base+'main/x86_64/'+file(n));verify(n)
 with cf.ThreadPoolExecutor(7)as pool:list(pool.map(download,sorted(need)))
 print('OK',len(need))
