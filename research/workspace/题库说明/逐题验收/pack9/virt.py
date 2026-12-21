from pathlib import Path as P
import json,sys,gzip,subprocess,tempfile,base64,zipfile,io,hashlib,os
ROOT=P(__file__).resolve().parent
LINUX=ROOT.parent/'linux5'
import gzip
def archive(n):
 b=gzip.open(LINUX/(n+'.gz')).read()
 i=0
 while i<len(b) and b[i:i+6]==b'070701':
  h=[int(b[i+6+8*j:i+14+8*j],16) for j in range(13)]
  i+=110;key=b[i:i+h[11]-1].decode();i=(i+h[11]+3)&~3
  yield key,h[1],b[i:i+h[6]]
  i=(i+h[6]+3)&~3


def run(image,files,limit=580):
 a=Archive()
 for k,b in files.items():a.add(k,b)
 with tempfile.TemporaryDirectory(dir=ROOT)as td:
  img=P(td)/'boot.img'
  a.write(P(td)/'over.gz')
  with img.open('wb')as out:
   for p in (LINUX/'core.gz',ROOT/(image+'.gz'),P(td)/'over.gz'):
    out.write(p.read_bytes());out.write(b'\0'*(-out.tell()%4))
  cmd=[str(LINUX/'qemu/qemu-system-x86_64.exe'),'-L',str(LINUX/'qemu/share'),'-machine','pc,accel=tcg','-cpu','max','-m','1450','-nodefaults','-no-user-config','-no-reboot','-display','none','-monitor','none','-serial','stdio','-nic','none','-kernel',str(LINUX/'vmlinuz-virt'),'-initrd',str(img),'-append','console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on']
  cmd=[os.path.relpath(x,ROOT)if os.path.isabs(x)else x for x in cmd]
  cmd[0]=str(LINUX/"qemu/qemu-system-x86_64.exe")
  log=subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=limit,check=False,creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode('utf8','replace')
  if 'DONE-0'not in log:raise RuntimeError(log[-940:])
  return log
class Archive:
 def __init__(self):self.entries={}
 def add(self,n,data=b'',m=0o100644,dev=(0,0)):
  n=n.strip('/');assert '..'not in n.split('/')
  if '/' in n:
   parent=n.rsplit('/',1)[0]
   if parent not in self.entries:self.add(parent,m=0o40755)
  self.entries[n]=(data,m,dev)
 def write(self,name):
  with gzip.open(name,'wb',compresslevel=2)as f:
   self.add('TRAILER!!!')
   for i,(n,(data,m,(maj,minr)))in enumerate(self.entries.items(),1):
    b=n.encode()+b'\0';h=b'070701'+b''.join(('%08x'%x).encode()for x in [i,m,0,0,1,0,len(data),0,0,maj,minr,len(b),0])+b
    f.write(h+b'\0'*(-len(h)%4)+data+b'\0'*(-len(data)%4))
