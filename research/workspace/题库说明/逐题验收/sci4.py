from sk4 import *
run([root('SCI')+s for s in tree['SCI'][1]if s.endswith('.md')])
for n in ['arcee-train/scicode-test-data','SciCode1/SciCode']:
 r=requests.get('https://huggingface.co/api/datasets/'+n,timeout=25)
 if r.status_code==200:
  j=r.json();print(n,j['sha'],[x['rfilename']for x in j['siblings']][:8])
