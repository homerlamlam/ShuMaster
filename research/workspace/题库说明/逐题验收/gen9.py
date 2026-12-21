from grab import *
src=P('linux5.py').read_text(encoding='utf-8-sig')
folder=P('pack9')
(folder/'virt.py').write_text("from pathlib import Path as P\nimport json,sys,gzip,subprocess,tempfile,base64,zipfile,io,hashlib,os\nROOT=P(__file__).resolve().parent\nLINUX=ROOT.parent/'linux5'\nimport gzip\ndef archive(n):\n b=gzip.open(LINUX/(n+'.gz')).read()\n i=0\n while i<len(b) and b[i:i+6]==b'070701':\n  h=[int(b[i+6+8*j:i+14+8*j],16) for j in range(13)]\n  i+=110;key=b[i:i+h[11]-1].decode();i=(i+h[11]+3)&~3\n  yield key,h[1],b[i:i+h[6]]\n  i=(i+h[6]+3)&~3\n\n\ndef run(image,files,limit=580):\n a=Archive()\n for k,b in files.items():a.add(k,b)\n with tempfile.TemporaryDirectory(dir=ROOT)as td:\n  img=P(td)/'boot.img'\n  a.write(P(td)/'over.gz')\n  with img.open('wb')as out:\n   for p in (LINUX/'core.gz',ROOT/(image+'.gz'),P(td)/'over.gz'):\n    out.write(p.read_bytes());out.write(b'\\0'*(-out.tell()%4))\n  cmd=[str(LINUX/'qemu/qemu-system-x86_64.exe'),'-L',str(LINUX/'qemu/share'),'-machine','pc,accel=tcg','-cpu','max','-m','1450','-nodefaults','-no-user-config','-no-reboot','-display','none','-monitor','none','-serial','stdio','-nic','none','-kernel',str(LINUX/'vmlinuz-virt'),'-initrd',str(img),'-append','console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on']\n  log=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=limit,check=True,creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode('utf8','replace')\n  if 'DONE-0'not in log:raise RuntimeError(log[-940:])\n  return log\n"+src[src.index('class Archive'):src.index('def build()')].replace('root/name','name'),encoding='utf8')
vf=folder/'virt.py'
vf.write_text(vf.read_text().replace('log=subprocess.run(cmd,','cmd=[os.path.relpath(x,ROOT)if os.path.isabs(x)else x for x in cmd]\n  cmd[0]=str(LINUX/"qemu/qemu-system-x86_64.exe")\n  log=subprocess.run(cmd,cwd=ROOT,').replace('timeout=limit,check=True','timeout=limit,check=False'))
sys.path.insert(0,'pack9')
from virt import *
cfg={'dialogue-parser':('realC','task1',['dialogue.json','dialogue.dot']),'log-summary-date-ranges':('realE','task0',['summary.csv']),'court-form-filling':('third6','task0',['sc100-filled.pdf']),'enterprise-information-search':('project6','task4',['answer.json']),'sqlite-db-truncate':('project6','task0',['recover.json']),'polyglot-c-py':('project6','task2',['polyglot/main.py.c']),'threejs-structure-parser':('project6','task6',['output/*.obj'])}

(folder/'cfg.json').write_text(json.dumps(cfg))
eng=P('guestnext6.py').read_text().split('for n,(k,run)')[0].replace('alarm(80)','alarm(360)').replace('660000000','950000000')+"import base64,zipfile\ndef export(group,folder,paths):\n buf=io.BytesIO()\n with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED)as z:\n  for p in paths:\n   if p.is_file():z.write(p,p.relative_to(folder))\n for line in base64.encodebytes(buf.getvalue()).splitlines():print('PAY',group,line.decode())\ndef submission(base,group):\n src=P('/work/delivery')/group\n if not src.exists():return\n for p in src.rglob('*'):\n  if p.is_file():\n   q=base/p.relative_to(src);q.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(p,q)\nfor n,(k,mode,outputs)in json.loads(P('/work/keys').read_bytes()).items():\n print('BEGIN',k,flush=True);setup(n)\n base=P('/app')\n if 'log-summary' in k:\n  command(k,['python3','/app/log_generator_deterministic.py'])\n  if mode=='gold':export('logs',base,(base/'logs').glob('*'))\n (base/'output').mkdir(exist_ok=True)\n if 'threejs' in k:command(k,['node','/app/gen_ground_truth.mjs'])\n if mode=='gold':\n  check(n,k,'blank')\n  command(k,['bash','/oracle/solve.sh'])\n  export(n,base,[p for g in outputs for p in base.glob(g)])\n else:submission(base,n)\n check(n,k,mode)\n"
(folder/'eng.py').write_text(eng)
def make(n):
 a=Archive();gold=Archive();pairs={}
 for key,mode,data in archive(n):
  if key in ['TRAILER!!!','work/start.py','work/keys']:continue
  if key.startswith('work/task'):
   if not any(key.split('/')[1]==t and n==im for im,t,o in cfg.values()):continue
   if '/oracle' in key or '/app/skills'in key:
    if mode>>12==8:gold.add(key,data,mode)
    continue
  if n=='pairB' and key.endswith('/patch'):continue
  a.add(key,data,mode)
 a.write(folder/(n+'.gz'))
 if n in ('office7','pairB'):return
 for k,(im,t,o)in cfg.items():
  if n==im:pairs[t]=[k,'gold',o]
 files={k:b for k,(b,m,d)in gold.entries.items()if m>>12==8}
 files.update({'work/keys':json.dumps(pairs).encode(),'work/start.py':eng.encode()})
 log=run(n,files,1050)
 (folder/(n+'.log')).write_text('\n'.join(x for x in log.splitlines()if not x.startswith('PAY ')),encoding='utf8')
 print(n,[l[:114]for l in log.splitlines()if l.startswith('RESULT')],flush=True)
 for t in list(pairs)+(['logs']if n=='realE'else[]):
  encoded=''.join(l.split()[2] for l in log.splitlines()if l.startswith('PAY '+t+' '))
  z=base64.b64decode(encoded);print(t,len(z),flush=True)
  f=folder/('logs.zip'if t=='logs'else pairs[t][0]+'.zip')
  f.write_bytes(z)
  with zipfile.ZipFile(f)as obj:assert obj.testzip()is None
if __name__=='__main__':
 import concurrent.futures
 with concurrent.futures.ThreadPoolExecutor(2)as pool:
  list(pool.map(make,sys.argv[1:]or['office7','pairB','realC','realE','project6','third6']))
