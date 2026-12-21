from collect import *
def refill(rel):
 p=TMP/'data/MS'/rel
 if p.exists():return
 with requests.get(hfl('MS',rel),stream=True,timeout=150) as r:
  r.raise_for_status()
  with p.with_suffix('.part').open('wb') as out:
   for x in r.iter_content(262144):out.write(x)
  P(out.name).replace(p)
 print(p,p.stat().st_size,flush=True)
jobs=[];dirs=readtrees()
for k,reg in {'SK':'tests/batch[0-9]+/test_(?!security_review).+py','WT':'data/.*/(workbooks|metadata/ExpectedWorkbook)/.*xlsx','SS':'evaluation/.*py','WE':'wordeval/(atomic|compositional)/metadata/manifest.json','TB':'(?!.*(?:crack|hash|feal|dna-|protein-|password|vulnerab|model-extraction|break-filter|leak|cell-seg)).+/tests/test_outputs.py','AV':'tasks/agentic_vbench_(?:assembly|repair|sequencing|understanding)/.*/steps/solve/tests/judge.py','FV':'tasks/[^/]+/tests/test.sh','PP':'src/(ppt_executor|utils).py','WB':'src/evals/actions.py','NL':'README.md','SCI':'eval/README.md'}.items():
 for f in dirs[k][1]:
  if re.fullmatch(reg,f):jobs.append((TMP/('data' if k in ['SK','WT','TB','AV','FV'] else 'docs')/k/f,gh(k,dirs[k][0],f)))
with cf.ThreadPoolExecutor(3) as pool:
 fs=[pool.submit(refill,k) for k in ['js/sveltejs__svelte_dataset.jsonl','ts/mui__material-ui_dataset.jsonl']]
 run(jobs,9)
 for f in fs:f.result()
print('done')
