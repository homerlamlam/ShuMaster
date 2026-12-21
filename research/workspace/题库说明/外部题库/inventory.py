from pathlib import Path as P
import json,subprocess as sp,requests,concurrent.futures as cf
D=json.loads(P('../正式题库规划.html').read_text('utf8').split('const data=')[1].split(';\nconst {areas')[0])
def tree(k):
 u=D['sources'][k][1]
 if k in ['SB','SW','MS','SP','SK','FL','FB','GD']:return
 try:
  if not P(k).exists():sp.run(['git','clone','--bare','--filter=blob:none','--depth','1','-q',u+'.git',k],check=True,timeout=100)
  s=sp.check_output(['git','--git-dir='+k,'ls-tree','-r','--name-only','HEAD']).decode()
  P(k+'.ls').write_text(s,'utf8')
  print(k,len(s.splitlines()),flush=True)
 except Exception as e:print(k,str(e)[:140],flush=True)
hf={'FB':'PatronusAI/financebench','GD':'openai/gdpval','SW':'princeton-nlp/SWE-bench_Verified','MS':'ByteDance-Seed/Multi-SWE-bench','OQ':'databricks/officeqa','O2':'databricks/officeqa-pro-v2','SS':'KAKA22/SpreadsheetBench','EV':'evalplus/humanevalplus','MB':'evalplus/mbppplus','SAB':'osunlp/ScienceAgentBench','SCI':'SciCode1/SciCode','SP':'xlangai/spider','OR':'CardinalOperations/IndustryOR','CM':'ChartMimic/ChartMimic','FL':'google/fleurs','TP':'osunlp/TravelPlanner','DA':'InfiAgent/InfiAgent-DABench','OD':'opendatalab/OmniDocBench','WS':'Workspace-Bench/Workspace-Bench'}
def index(k):
 try:
  r=requests.get('https://huggingface.co/api/datasets/'+hf[k],timeout=30);d=r.json()
  P(k+'.hf').write_text(json.dumps(d),'utf8');print(k,r.status_code,len(d.get('siblings',[])),flush=True)
 except Exception as e:print(k,e)
if __name__=='__main__':
 with cf.ThreadPoolExecutor(7) as ex:list(ex.map(index,hf));list(ex.map(tree,D['sources']))
