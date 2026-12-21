from collect import *
dirs=readtrees()
def gitget(k,reg,where):
 return [(TMP/where/k/f,gh(k,dirs[k][0],f)) for f in dirs[k][1] if re.fullmatch(reg,f,re.I)]
def hfget(k,reg):
 return [(TMP/'data'/k/r['rfilename'],hfl(k,r['rfilename'])) for r in hf(k)['siblings'] if re.fullmatch(reg,r['rfilename'])]
j=[]
for k,r in {'GIF':'cli/analysis.py|scripts/validate_results.py','CF':'CFBenchmark-OpenFinData/src/get_score.py|CFBenchmark-basic/src/CFBenchmark.py|README-CN.md','MF':'lean/src/(test|valid).lean','MS':'multi_swe_bench/harness/(report|test_result).py','DC':'Design2Code/metrics/multi_processing_eval.py','SK':'tests/batch1/test_xlsx.py','DA':'examples/DA-Agent/README.md','PP':'src/.*match.*py','SS':'evaluation/parity_test.py','TB':'README.md','PR':'scripts/download_data.py','FV':'tasks/reconstruct-footage-astra/tests/run_verifier.py'}.items():j+=gitget(k,r,'docs')
for k,r in {'SS':'.*.tar.gz','DA':'(?!)','SAB':'ScienceAgentBench.csv|data/verified.*parquet','SCI':'problems.*jsonl','SP':'.*/validation.*parquet','WT':'(?!)','SW':'data/test.*parquet','MS':'.*jsonl','EV':'test.jsonl','MB':'data/test.*parquet','FB':'.*jsonl','TP':'(test|validation).csv','KRA':'workload/(archeology|astronomy|environment|legal|wildfire).json','GD':'data/.*parquet','OR':'IndustryOR.json','OD':'OmniDocBench.json','WS':'task.*metadata_table.csv','TA':'(?!)'}.items():
 if k not in ('WT','TA','DA'):j+=hfget(k,r)
for k,r in {'WE':'wordeval/.*/cases.jsonl','DA':'examples/DA-Agent/data/da-dev-(labels|questions).jsonl','TAT':'dataset_raw/.*(test_gold|dev).json','WB':'data/processed/tasks_and_outcomes/[^/]*.csv','WT':'.*/enronfuse_150_test.parquet','CF':'.*/data/.*/[^/]*\\.(arrow|json)','NL':'generation_data/(test|dev).jsonl','TA':'echr_(dev|test).json','TP':'database/(test|validation)_ref_info.jsonl'}.items():j+=gitget(k,r,'data')
run(j,9)
j=[]
for k,r in {'AV':'tasks/.*/steps/solve/(instruction.md|tests/test.sh)','FV':'tasks/[^/]+/instruction.md','PP':'PPT_test_input/.*json','TB':r'^(?!.*(?:crack|hash|feal|dna-|protein-|password|vulnerab|model-extraction|break-filter|leak|cell-seg)).+/(instruction.md|tests/test.sh)','SK':'tasks/batch[0-9]+/(?!security-review).+md','MF':'informal/.*json'}.items():j+=gitget(k,r,'data')
j+=hfget('PR','.*/generation_task/instructions.md')
run(j,11)
print('done')
