from sk4 import *
import ast,copy,unicodedata
src=path(root('TP')+'evaluation/hard_constraint.py').read_bytes()
t=ast.parse(src);t.body=[n for n in t.body if isinstance(n,ast.FunctionDef)and n.name=='is_valid_transportation']
assert len(t.body)==1 and not any(isinstance(n,(ast.Import,ast.ImportFrom))for n in ast.walk(t))
scope={};exec(compile(t,'transport','exec'),scope)
original=scope['is_valid_transportation']
def transport(question,days):
 if len(days)!=int(question['days']) or any(not isinstance(d.get('transportation'),str)or not d['transportation'].strip()for d in days):return '提交不完整'
 clean=copy.deepcopy(days)
 for d in clean:
  s=unicodedata.normalize('NFKC',d['transportation'])
  s=re.sub(r'(?i)\bself[\s\-‐‑–—]+driving\b','Self-driving',s)
  d['transportation']=re.sub(r'(?i)\bflight\b','Flight',s)
 return original(question,clean)[0]
def action_gate(expected,attempt,matched):
 if not expected:return '需核最终答复' if not attempt else '需核额外动作'
 return '动作相符' if matched else '动作不符'
if __name__=='__main__':
 D=json.loads(P('rows.json').read_bytes())
 for k,d in D.items():
  if k.startswith('TP:'):
   q=dict(d,days=int(d['days']),local_constraint=ast.literal_eval(d['local_constraint']));rule=q['local_constraint']['transportation']
   if not rule:continue
   cases=['flight','FLIGHT','Flight'] if rule=='no flight'else ['self-driving','SELF DRIVING','Self‑Driving']
   for x in cases:
    a=[{'transportation':x}for _ in range(q['days'])]
    assert transport(q,a)is False and a[0]['transportation']==x
   assert transport(q,[])=='提交不完整'and transport(q,[{'transportation':'train'}]*q['days'])is True
   print(k,'ok')
  if k.startswith('WB:')and not ast.literal_eval(d['outcome']):
   assert action_gate([],[],True)=='需核最终答复'
   assert action_gate([],['extra'],True)=='需核额外动作'
   print(k,'ok')
