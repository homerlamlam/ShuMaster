from apk5 import *
import stat,subprocess,os,sys
class Archive:
 def __init__(self):self.entries={}
 def add(self,n,data=b'',m=0o100644,dev=(0,0)):
  n=n.strip('/');assert '..'not in n.split('/')
  if '/' in n:
   parent=n.rsplit('/',1)[0]
   if parent not in self.entries:self.add(parent,m=0o40755)
  self.entries[n]=(data,m,dev)
 def write(self,name):
  with gzip.open(root/name,'wb',compresslevel=2)as f:
   self.add('TRAILER!!!')
   for i,(n,(data,m,(maj,minr)))in enumerate(self.entries.items(),1):
    b=n.encode()+b'\0';h=b'070701'+b''.join(('%08x'%x).encode()for x in [i,m,0,0,1,0,len(data),0,0,maj,minr,len(b),0])+b
    f.write(h+b'\0'*(-len(h)%4)+data+b'\0'*(-len(data)%4))
def build():
 a=Archive()
 for n in sorted(need):
  verify(n)
  with tarfile.open(root/file(n),ignore_zeros=True)as t:
   for entry in t:
    s=entry.name
    if not s.startswith(('bin/','sbin/','lib/','usr/','etc/'))or '/__pycache__/'in s or s.startswith(('usr/share/locale','usr/share/doc')):continue
    if entry.isfile():a.add(s,t.extractfile(entry).read(),0o100000|entry.mode&0o777)
    if entry.issym():a.add(s,entry.linkname.encode(),0o120777)
    if entry.islnk()and entry.linkname in a.entries:a.entries[s]=a.entries[entry.linkname]
 for n in ['proc','sys','dev','root','run','tmp','work','etc','var']:a.add(n,m=0o41777 if n=='tmp'else 0o40755)
 for n in ['sh','mount','poweroff','ls','cat','uname','timeout','sed','grep','find','awk','tar','gzip','su','chown','xargs','head','cp','mv','mkdir','date','echo']:
  if 'bin/'+n not in a.entries:a.add('bin/'+n,b'busybox.static',0o120777)
 a.add('etc/passwd',b'root:x:0:0:root:/root:/bin/sh\nguest:x:1000:1000:guest:/work:/bin/sh\n')
 a.add('etc/group',b'root:x:0:\nguest:x:1000:\n')
 a.add('dev/console',m=0o20600,dev=(5,1))
 a.add('init',b"""#!/bin/busybox.static sh
export PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME=/work PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
/bin/busybox.static mount -t proc proc /proc
/bin/busybox.static mount -t sysfs sysfs /sys
/bin/busybox.static mount -t devtmpfs devtmpfs /dev
echo BOOTED
uname -a
ls /sys/class/net
python3 -V
git --version
chown -R 1000:1000 /work
cd /work
/bin/busybox.static su guest -s /bin/sh -c 'python3 -B /work/start.py'
echo DONE-$?
/bin/busybox.static poweroff -f
""",0o100755)
 a.write('core.gz')
def boot(a,name,limit=300,mem=1300):
 a.write(name+'.gz')
 with (root/(name+'.img')).open('wb')as out:
  for file in ['core.gz',name+'.gz']:
   out.write((root/file).read_bytes());out.write(b'\0'*(-out.tell()%4))
 cmd=[str(root/'qemu/qemu-system-x86_64.exe'),'-L',str(root/'qemu/share'),'-machine','pc,accel=tcg','-icount','shift=1,sleep=off','-cpu','max','-m',str(mem),'-nodefaults','-no-user-config','-no-reboot','-display','none','-monitor','none','-serial','stdio','-nic','none','-kernel',str(root/'vmlinuz-virt'),'-initrd',str(root/(name+'.img')),'-append','console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on']
 with (root/(name+'.log')).open('wb')as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=limit,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
if __name__=='__main__':
 build();a=Archive();a.add('work/start.py',b'import pytest,os,sys;print(os.getuid(),pytest.__version__,sys.platform)');boot(a,'probe',120,680)
