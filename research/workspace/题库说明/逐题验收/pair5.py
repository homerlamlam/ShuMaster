from swget5 import *
from linux5 import Archive,boot
import tarfile,zipfile
def deps(a):
 for p in base.glob('*.whl'):
  with zipfile.ZipFile(p)as z:
   for f in z.namelist():
    if f.endswith('/')or f.startswith(('babel/locale-data/','pygments/styles/'))and not f.endswith(('en.dat','root.dat','en_US.dat','.py')):continue
    a.add('work/vendor/'+f,z.read(f))
    if f.startswith('setuptools/_distutils/'):a.add('work/vendor/distutils/'+f.split('/',2)[2],z.read(f))
 with tarfile.open('linux5/MarkupSafe-2.1.5.tar.gz')as t:
  for f in t:
   if '/src/markupsafe/'in f.name and f.name.endswith('.py'):a.add('work/vendor/markupsafe/'+f.name.split('/')[-1],t.extractfile(f).read())
def make(keys,name):
 a=Archive();deps(a)
 for k in keys:
  d=D[k];folder='work/'+k[3:]+'/'
  with tarfile.open(loc(k))as t:
   for e in t:
    if not e.isfile() or '/'not in e.name:continue
    f=e.name.split('/',1)[1]
    if f.startswith(('docs/','doc/','.github/','django/conf/locale/','django/contrib/admin/locale/','django/contrib/auth/locale/','django/contrib/gis/locale/','django/contrib/flatpages/locale/','django/contrib/sites/locale/','django/contrib/contenttypes/locale/','django/contrib/sessions/locale/','sphinx/locale/'))and '/en/'not in f and not f.endswith('.py'):continue
    if f.endswith(('.mo','.po'))and '/en/'not in f:continue
    a.add(folder+f,t.extractfile(e).read(),0o100000|e.mode&0o777)
  for field in ['test_patch','patch']:a.add(folder+field,d[field].encode())
  a.add(folder+'target.json',json.dumps(json.loads(d['FAIL_TO_PASS'])).encode())
 a.add('work/keys',json.dumps(keys).encode());a.add('work/start.py',P('swguest5.py').read_bytes())
 boot(a,name,1050,980)
if __name__=='__main__':make(['SW:django__django-16877','SW:sphinx-doc__sphinx-9711'],'pairB')
