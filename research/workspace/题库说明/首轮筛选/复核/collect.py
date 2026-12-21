from pathlib import Path as P
import csv,sys,json,os,re,requests,subprocess as sp,concurrent.futures as cf,time,hashlib,urllib.parse as up
E=P('../../外部题库'); F=P('../../第三方逐题目录'); ROOT=P('../../../ShuMaster'); TMP=P('temp');OUT=P('..');T=P('证据')
def read(p):return p.read_text('utf-8-sig')
def csvrows(p):return csv.reader(p.open(encoding='utf-8-sig',newline=''))
def folder(k):return P(k) if k in ('SB','SW','MS','SP') else E/k
def git(k,*args):return sp.check_output(['git','-c','core.quotepath=false','--git-dir='+str(folder(k)),*args]).decode().strip()
def hf(k):return json.loads(read(E/(k+'.hf')))
def sbrows():return list(csvrows(P('../../SkillsBench候选题.csv')))[1:]
base={r[0]:r[10] for r in list(csvrows(F/'来源覆盖.csv'))[1:]}
base.update(SB='https://github.com/benchflow-ai/skillsbench',SP='https://github.com/taoyds/test-suite-sql-eval')
old=json.loads(read(ROOT/'frozen.json'))['revision']
def download(j):
 p,u=j
 if p.is_file() and p.stat().st_size>0:return
 p.parent.mkdir(parents=True,exist_ok=True)
 for tr in range(3):
  try:
   r=requests.get(u,timeout=40);r.raise_for_status()
   if len(r.content)>220000000:raise Exception('oversized')
   p.write_bytes(r.content)
   return
  except Exception as ex:err=str(ex)[:130];time.sleep(0.7+tr)
 print(p,err,flush=True)
def run(jobs,n=10):
 print('jobs',len(jobs),flush=True)
 with cf.ThreadPoolExecutor(n) as pool:list(pool.map(download,jobs))
def gh(k,sha,f):return base[k].replace('github.com','raw.githubusercontent.com')+'/'+sha+'/'+f
def hfl(k,f):
 d=hf(k);return 'https://huggingface.co/datasets/'+d['id']+'/resolve/'+d['sha']+'/'+f
def trees():
 dirs={}
 for k,url in base.items():
  if 'github.com' not in url:continue
  if not folder(k).exists():
   try:sp.run(['git','clone','--bare','--filter=blob:none','--depth=1','-q',url+'.git',k],check=True,timeout=60)
   except Exception:continue
  ref=old if k=='SB' else git(k,'rev-parse','HEAD')
  dirs[k]=[ref,git(k,'ls-tree','-r','--name-only',ref).splitlines()]
 if 'SB' in dirs:
  ref=git('SB','rev-parse','HEAD');dirs['SBnew']=[ref,git('SB','ls-tree','-r','--name-only',ref).splitlines()]
 T.mkdir(exist_ok=True)
 (T/'trees.json').write_text(json.dumps(dirs,ensure_ascii=False),'utf8')
 return dirs
def readtrees():return json.loads(read(T/'trees.json'))
if __name__=='__main__':
 dirs=trees()
 jobs=[];sa={}
 pats={'SAB':'evaluation/harness/grading.py|evaluation/harness/run_evaluation.py','SCI':'eval/scripts/test_generated_code.py|eval/inspect_ai/scicode.py','KRA':'benchmark/evaluator.py','GIF':'scripts/dataset_configurations.csv|scripts/eval.*py','TA':'evaluation.py','SO':'src/socbench/scoring.py','AD':'src/agentdojo/task_suite/task_suite.py|src/agentdojo/default_suites/v1/.*/user_tasks.py','CAD':'QA/scoring/qa_score.py|CodeEdit/pipeline/runner.py','BO':'kpis/kpi_calculator.py|service/worker/requirements/production.txt','GR':'grid2op/utils/l2rpn_2020_scores.py','TAT':'tatqa_eval.py|tatqa_metric.py','CF':'CFBenchmark-OpenFinData/src/evaluator/evaluator.py|CFBenchmark-basic/.*eval.*py','SS':'evaluation/(evaluation|open_spreadsheet).py','WT':'grader/scorer_v2.py','WE':'evaluation/evaluator.py|scripts/evaluate_wordeval.py','PP':'src/evaluate.py','PR':'judge.py|scoring.py','OD':'src/core/metrics.py','WB':'src/evals/(evaluation|metrics).py','WS':'evaluation/src/agent_as_a_judge.py|docs/evaluation.md','DA':'examples/DA-Agent/eval_closed_form.py','SP':'evaluation.py|exec_eval.py','SW':'swebench/harness/(run_evaluation|grading).py','MS':'.*/evaluation.py|.*run_evaluation.py','EV':'evalplus/evaluate.py','DC':'Design2Code/.*/.*(visual|metric).*py','OR':'eval/execute.py','NL':'evaluate_submission.sh','TP':'evaluation/(eval|hard_constraint|commonsense_constraint).py','SK':'eval.py|config/benchmark_config.yaml','CM':'chart2code/tasks/(code4evaluation|gpt4evaluation).py','AV':'docs/VERIFIER_DESIGN.md'}
 for k,(sha,files) in dirs.items():
  if k=='SBnew':continue
  for f in files:
   if re.fullmatch(r"(?i)(readme(\.md|\.rst)?|licen[cs]e[^/]*|[a-z]+_license|notice|pyproject.toml|requirements.txt|data_license.*)",f) or k in pats and re.fullmatch(pats[k],f):
    jobs.append((TMP/'docs'/k/f,gh(k,sha,f)))
 for f in E.glob('*.hf'):
  k=f.stem;d=hf(k)
  if k in ('OQ','O2','SK') or 'siblings' not in d:continue
  for q in d['siblings']:
   fn=q['rfilename']
   if re.fullmatch(r'(?i)(README.md|LICENSE[^/]*)',fn):jobs.append((TMP/'docs'/('hf-'+k)/fn,hfl(k,fn)))
 run(jobs)
 jobs=[]
 for row in sbrows():
  i=row[3];pre='tasks/'+i+'/';key=next((k for k in ['SB','SBnew'] if pre+'task.md' in dirs[k][1]),None)
  if not key:print('unknown task',i);continue
  sha,files=dirs[key];sa[i]=key
  if i in ['software-dependency-audit','dapt-intrusion-detection']:continue
  for f in ['task.md','verifier/test_outputs.py','environment/Dockerfile']:
   if pre+f in files:jobs.append((TMP/'SB'/i/f,gh('SB',sha,pre+f)))
 (T/'sb.json').write_text(json.dumps(sa),'utf8')
 run(jobs)
 print('done')
