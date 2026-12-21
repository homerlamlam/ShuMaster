from pathlib import Path as P
import sys,subprocess,json,concurrent.futures as cf
root=P('pack9').resolve()
keys=list(json.loads((root/'mapping.json').read_bytes()).values())
def one(i):
 k=keys[i]
 cmd=[sys.executable,'-I','-B','-X','utf8',root/'worker.py',k,root/k/'reference']
 r=subprocess.run(cmd,capture_output=True)
 print(k,r.returncode,(r.stdout+r.stderr).decode('utf8','replace')[-480:],flush=True)
with cf.ThreadPoolExecutor(3)as pool:list(pool.map(one,map(int,sys.argv[1:])))
