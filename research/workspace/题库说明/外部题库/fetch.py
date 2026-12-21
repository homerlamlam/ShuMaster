from inventory import *
import re,os
def ls(k):return sp.check_output(['git','-c','core.quotepath=false','--git-dir='+k,'ls-tree','-r','--name-only','HEAD']).decode().splitlines()
def rev(k):return sp.check_output(['git','--git-dir='+k,'rev-parse','HEAD']).decode().strip()
def hfpaths(k):return [r['rfilename'] for r in json.load(open(k+'.hf'))['siblings']]
def get(job):
 k,f,url=job
 path=P('cache')/k/f
 if path.exists():return
 try:
  path.parent.mkdir(parents=True,exist_ok=True)
  with requests.get(url,timeout=65,stream=True) as r:
   r.raise_for_status()
   with path.with_suffix(path.suffix+'.part').open('wb') as out:
    for b in r.iter_content(131072):
     out.write(b)
     if out.tell()>350000000:raise ValueError('oversize')
   P(out.name).replace(path)
 except Exception as e:print(k,f,str(e)[:85],flush=True)
def gitjobs(k,reg):
 u=D['sources'][k][1].replace('github.com','raw.githubusercontent.com')+'/'+rev(k)+'/'
 return [(k,f,u+f) for f in ls(k) if re.search(reg,f)]
def hfj(k,reg):
 sha=json.load(open(k+'.hf'))['sha']
 return [(k,f,'https://huggingface.co/datasets/'+hf[k]+'/resolve/'+sha+'/'+f) for f in hfpaths(k) if re.search(reg,f)]
def run(j):
 print('jobs',len(j),flush=True)
 with cf.ThreadPoolExecutor(12) as ex:list(ex.map(get,j))
 print('done')
if __name__=='__main__':
 jobs=[]
 for k,rg in {'WE':'wordeval/.*/manifest.json','KRA':'task_fixtures.json','TA':'echr_(test|dev).json','SO':'benchmark-v0.parquet','TAT':'dataset_raw/.*(dev|test_gold).json','CF':'data/.*json$','WT':'enronfuse_150_test.parquet|/QuestionVariations.json','WB':'tasks_and_outcomes/[^/]+.csv$','DA':'dev-questions.jsonl','WS':'lite_task_rubrics_pass_rate.csv','DC':'id_to_url_mapping.json','NL':'(dev|test).jsonl','AD':'default_suites/v1/[^/]+/user_tasks.py','TP':'README.md','PR':'README.md','CAD':'README.md','GIF':'all_datasets.yaml','CM':'README.md','GR':'^README.rst','BO':'^README.md','OR':'README.md','MF':'^README.md'}.items():jobs+=gitjobs(k,rg)
 for k,rg in {'FB':'jsonl','GD':'^data/.*parquet','SW':'parquet','OQ':'^officeqa_full.csv','O2':'^officeqa_pro_v2.csv','SS':'tar.gz','EV':'test.jsonl','MB':'parquet','SAB':'csv','SCI':'jsonl','SP':'validation.*parquet','OR':'IndustryOR.json','TP':'^(test|validation).csv','OD':'^OmniDocBench.json','MS':'jsonl$'}.items():jobs+=hfj(k,rg)
 run(jobs)
