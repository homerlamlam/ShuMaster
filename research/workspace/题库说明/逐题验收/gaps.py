from grab import *
def info(k):return json.loads(P(k+'.json').read_bytes())
def link(k,s):
 n,h,ls=info(k)
 assert s in ls,(k,s)
 return ('https://huggingface.co/datasets/' if k in ('SEC03','SCI09') else 'https://github.com/')+n+'/blob/'+h+'/'+s
def selected(k):
 ls=info(k)[2]
 return [s for s in ls if s in ['LICENSE','LICENSE.txt','README.md'] or re.fullmatch({
 'SEC01':r'data/realKnownCause/.*csv|labels/combined_(windows|labels).json|nab/scorer.py',
 'SEC02':r'.*/(groundtruth|package.json|pom.xml|go.mod|composer.json|pyproject.toml|Pipfile)',
 'SCI09':'solar/D/.*','SEC03':'data/test-.*parquet','FIN08':'dataset/dev.json|code/evaluate/evaluate.py',
 'FIN7B':'Financial Rigor Test/.*csv','FU':'src/gift_eval/data.py|scripts/dataset_configurations.csv',
 'IND08':'flexible-jobshop/(README.md|instances/(json/mk0[1-3].json|fjsp/Brandimarte1993/mk0[1-3].txt))'}[k],s)]
keys='SEC01 SEC02 SCI09 SEC03 FIN08 FIN7B FU IND08'.split()
if __name__=='__main__':run([link(k,s)for k in keys for s in selected(k)])
