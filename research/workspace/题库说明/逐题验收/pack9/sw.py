from pathlib import Path as P
import os,sys,json,re,subprocess,time
def run(cmd,lim=440):
 try:
  r=subprocess.run(cmd,capture_output=True,timeout=lim,env={**os.environ,'PYTHONPATH':os.getcwd()+':/work/vendor','PYTHONDONTWRITEBYTECODE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','TZ':'UTC','LANG':'C.UTF-8','SETUPTOOLS_USE_DISTUTILS':'local'})
  msg=(r.stdout+r.stderr).decode('utf8','replace')
  return [r.returncode,msg[-680:],re.findall(r'(?:Ran (\d+) tests?|([0-9]+) passed)',msg)]
 except subprocess.TimeoutExpired:return [124,'timeout',[]]
for k in json.loads(P('/work/keys').read_bytes()):
 os.chdir('/work/'+k[3:])
 print('START',k,flush=True)
 targets=json.loads(P('target.json').read_bytes())
 dg='django'in k
 if dg:
  files=[s[6:-3].replace('/','.')for s in re.findall(r'^\+\+\+ b/(tests/.*\.py)$',P('test_patch').read_text(),re.M)if '/test_'in s or s.endswith('/tests.py')]
  if k.endswith('16877'):files=['template_tests.filter_tests.test_escapeseq','template_tests.filter_tests.test_escape','template_tests.filter_tests.test_escapejs']
  cmd=['python3','tests/runtests.py','--parallel','1','--verbosity','2',*files]
 else:
  cmd=['python3','-m','pytest','-q','-p','no:cacheprovider','--disable-warnings','-o','addopts=',*targets]
  if k.endswith('9711'):cmd.append('tests/test_errors.py')
 for patch in ('test_patch','patch'):
  x=run(['git','apply','--no-index',patch]);print('APPLY',k,patch,x[0],x[1][:150],flush=True)
  if x[0]:break
  if patch=="test_patch":continue
  result=run(cmd);print('CASE '+json.dumps([k,patch,result]),flush=True)
