from collect import *
ds=readtrees()
jobs=[]
for k,rg in {'CAD':r'edit-bench/.+parquet','CM':r'preview/.+parquet','FL':r'data/.+/test.tsv','SO':r'(?!)'}.items():
 if k!='SO':
  for r in hf(k)['siblings']:
   f=r['rfilename']
   if re.fullmatch(rg,f):jobs.append((TMP/'data'/k/f,hfl(k,f)))
for k,rg in {'SO':'data/benchmark-v0.parquet|src/socbench/index.py|src/socbench/hashing.py','PP':r'src/(dataset|pptx_check).py|main.py','SAB':'run_eval.py','BO':r'testcases/[^/]+/models/config.json','GR':r'grid2op/data/l2rpn.*/config.py','TP':r'database/README.md','SK':'eval.py','DA':'examples/DA-Agent/eval_closed_form.py','SAB':'run_eval.py','CM':'chart2code/utils/evaluator/chart_type_evaluator.py','DC':'id_to_url_mapping.json'}.items():
 sha,files=ds[k]
 for f in files:
  if re.fullmatch(rg,f):jobs.append((TMP/('data' if k in ['BO','GR','DC'] or f.endswith('parquet') else 'docs')/k/f,gh(k,sha,f)))
run(jobs,7)
print('done')
