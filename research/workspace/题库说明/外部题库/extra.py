from more import *
hf.update(SK='GeniusHTX/SWE-Skills-Bench',KRA='eugenie-y/KramaBench')
if __name__=='__main__':
 for k in ['SK','KRA']:index(k)
 for k in ['CAD','CM']:
  r=requests.get('https://huggingface.co/api/datasets/'+hf[k]+'?blobs=true').json()
  print(k,[(p['rfilename'],p.get('size')) for p in r.get('siblings',[])][:6],flush=True)
 jobs=hfj('PR','/instructions.md$')+hfj('WS','metadata_table.csv$')+gitjobs('SO','benchmark_config.yaml|README.md')
 for k in ['SK','KRA']:
  if 'siblings' in json.load(open(k+'.hf')):print(k,len(hfpaths(k)),hfpaths(k)[:5])
 run(jobs)
