from sk5 import *
urls=[root('SK')+q for q in tree['SK'][1] if q.startswith('docker/')and q.endswith('/Dockerfile')]
if __name__=='__main__':
 run(urls)
 for u in urls:
  if '/pytorch/'in u:
   print([s[:150]for s in path(u).read_text().splitlines() if 'github.com'in s or 'checkout'in s or 'ARG 'in s])
 for x in d['skills']:
  if x['id']in tasks:print(json.dumps([tasks[x['id']],x['environment']['base_image'],x['environment']['evaluation']]),flush=True)
