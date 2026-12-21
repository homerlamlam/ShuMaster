from gaps import *
def url(k,s):
 repo,sha,ls=info(k);assert s in ls
 return ('https://huggingface.co/datasets/' if k in ['PI4','RC4']else 'https://github.com/')+repo+'/blob/'+sha+'/'+s
def raw4(k,s):return path(url(k,s))
def files4(k):
 for s in info(k)[2]:
  if s in ['README.md','LICENSE','LICENSE.txt']or re.fullmatch({'PI4':'score.py|data/test.jsonl|FROZEN.json','RC4':'small/csv/.*','CF4':'.*test.json','TAB4':'evaluation.py|echr_test.json','SEC2B':r'[^/]+/Reference/.*json|[^/]+/[^/]+/(?:go.mod|package.json|pom.xml|package-lock.json|requirements.txt|Cargo.lock|Cargo.toml|yarn.lock)','PY4':'package.json'}[k],s):yield s
if __name__=='__main__':run([url(k,s)for k in ['PI4','RC4','CF4','SEC2B','TAB4','PY4']for s in files4(k)])
