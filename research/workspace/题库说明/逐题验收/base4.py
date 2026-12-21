from grab import *
from urllib.parse import quote
data=json.loads(P('rows.json').read_bytes())
def items():
 for k,d in data.items():
  if not k.startswith(('MS:','SW:')):continue
  repo=d['repo']if 'repo'in d else k[3:].split('#')[0]
  sha=d['base_commit']if 'repo'in d else d['base']['sha']
  assert re.fullmatch('[a-f0-9]{40}',sha)
  files={}
  for patch in (d.get('patch',d.get('fix_patch')),d['test_patch']):
   for f in re.findall('^--- a/([^\\t\\n]+)',patch,re.M):
    assert not re.search(r'(^/|:|\\\\|(^|/)\\.\\.(/|$)|(^|/)\\.git(/|$))',f,re.I)
    files[f]='https://github.com/'+repo+'/blob/'+sha+'/'+quote(f)
  yield k,files
if __name__=='__main__':run([u for k,v in items()for u in v.values()])
