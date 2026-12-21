from grab import *
import subprocess
def parse(s):
 p=subprocess.run(['git','apply','--numstat','-'],input=(s.rstrip('\n')+'\n').encode('utf8'),capture_output=True,timeout=15)
 return len(p.stdout.splitlines()) if not p.returncode else 0
d=json.loads(P('rows.json').read_bytes())
for key,x in d.items():
 if key.startswith(('SW:','MS:')):
  s=x.get('patch',x.get('fix_patch'));t=x['test_patch']
  assert not parse('incomplete')
  print(json.dumps([key,parse(s),parse(t)]),flush=True)
