from fetch import *
hf.update(CAD='BenchCAD/BenchCAD',PR='PresentBench/PresentBench',DC='SALT-NLP/Design2Code')
if __name__=='__main__':
 for k in ['CAD','PR','DC']:index(k)
 jobs=[]
 for k,rg in {'WE':'/cases.jsonl','KRA':'^README.md','DC':'README.md','CF':'basic/data/.*arrow','AV':'^tasks/.*/instruction.md$','FV':'^tasks/[^/]+/instruction.md','PP':'^PPT_test_input/.*json$','TB':r'^(?!.*(?:crack|hash|feal|dna-|protein-|password|vulnerab|model-extraction|break-filter|leak|cell-seg)).+/instruction.md$','MF':'informal/.*json$'}.items():jobs+=gitjobs(k,rg)
 jobs+=hfj('FL','/test.tsv$')+hfj('WS','metadata.json$')
 run(jobs)
