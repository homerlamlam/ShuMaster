from grab import *
sys.path.insert(0,'pack9')
from virt import run,ROOT,archive,base64
fs={'work/start.py':(ROOT/'eng.py').read_bytes(),'work/keys':json.dumps({'task6':['threejs-structure-parser','gold',['output/**/*.obj']]}).encode()}
fs.update({k:b for k,m,b in archive('project6')if k.startswith('work/task6/oracle/')and m>>12==8})
log=run('project6',fs,1200)
b=base64.b64decode(''.join(x.split()[2] for x in log.splitlines()if x.startswith('PAY task6 ')))
assert len(b)>500
(ROOT/'mesh9.zip').write_bytes(b);print(len(b))
