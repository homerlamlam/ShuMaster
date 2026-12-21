from sk4 import *
def manifests():
 return {r[4]:root('AV')+next(s for s in tree['AV'][1]if '/'+r[4][3:]+'/task.toml'in s)for r in tab('1180题运行记录.csv')if r[4].startswith('AV:') and r[7]=='保留待适配'}
if __name__=='__main__':
 run([root('KRA')+'benchmark/fixtures/answer_type_fixtures.json']+list(manifests().values()))
 s=path(root('SAB')+'README.md').read_text()
 u=re.search(r'\[here\]\((https://buckeyemailosu-my.sharepoint.com/[^)]+)',s)[1]
 with requests.get(u+'?download=1',stream=True,timeout=60)as r:
  print(r.status_code,r.headers.get('Content-Type'),r.headers.get('Content-Length'),next(r.iter_content(8)))
  if r.status_code==200 and 'html'not in r.headers.get('Content-Type','').lower():print('binary')
