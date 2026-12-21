from grab import *
import subprocess as sp
def get(item):
 k,n=item
 try:
  if k in ('SCI09','SEC03'):
   r=requests.get('https://huggingface.co/api/datasets/'+n,timeout=40);r.raise_for_status();a=r.json();q=[n,a['sha'],[x['rfilename']for x in a['siblings']]]
  else:
   loc='repo/'+k
   env={**os.environ,'GIT_TERMINAL_PROMPT':'0'}
   if not P(loc).exists():sp.run(['git','clone','-q','--bare','--filter=blob:none','--depth=1','https://github.com/'+n+'.git',loc],check=True,timeout=90,env=env)
   def run(*args):return sp.check_output(['git','-C',loc,'-c','core.quotepath=false',*args]).decode().strip()
   q=[n,run('rev-parse','HEAD'),run('ls-tree','-r','--name-only','HEAD').splitlines()]
  P(k+'.json').write_text(json.dumps(q),'utf8');print(k,len(q[2]),flush=True)
 except Exception as e:print(k,str(e)[:92])
if __name__=='__main__':
 targets={'SCI09':'Salesforce/GiftEval','SEC03':'gretelai/gretel-pii-masking-en-v1','SEC01':'numenta/NAB','SEC02':'DeepBitsTechnology/sbom-benchmark','SEC2B':'nokia-steward/SBOM-QA','IND08':'ScheduleOpt/benchmarks','FIN07':'alipay/financial_evaluation_dataset','FIN7B':'SUFE-AIFLM-Lab/FinEval','FIN08':'czyssrs/FinQA','FU':'SalesforceAIResearch/gift-eval'}
 with cf.ThreadPoolExecutor(4)as pool:list(pool.map(get,targets.items()))
