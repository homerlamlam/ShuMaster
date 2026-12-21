from grab import *
import ast,zipfile,types
scores={}
for k,f,sha,names in map(json.loads,P('assets5.log').read_text().splitlines()):
 if not k.startswith(('AV:exp-disfluency','AV:exp-content-cut')):continue
 blob=path(next(r[15]for r in tab('1342题项目状态.csv') if r[4]==k)).read_bytes()
 assert hashlib.sha256(blob).hexdigest()=='31337e2c2daf8813e6aecd4a00d454c6ab1a11d41e7a225683f71bb22309be3c'
 node=next(x for x in ast.parse(blob).body if isinstance(x,ast.FunctionDef)and x.name=='_greedy_match')
 scope={'CutRange':types.SimpleNamespace}
 exec(compile(ast.Module(body=[node],type_ignores=[]),'official','exec'),scope)
 assert hashlib.sha256(P(f).read_bytes()).hexdigest()==sha
 data=json.loads(zipfile.ZipFile(f).read('golden/cuts.json'))
 def cuts(delta):
  return [types.SimpleNamespace(start_s=c['start_ms']/1000+delta,end_s=c['end_ms']/1000+delta,tol_start_s=c.get('tol_start_s'),tol_end_s=c.get('tol_end_s'))for c in data['cuts']]
 gold=cuts(0)
 scores[k]=[scope['_greedy_match'](gold,x,data['tolerance_each_side_s'])[0]for x in (gold,[],cuts(1))]
 assert scores[k]==[len(gold),0,0]
print(scores)
P('cuts8.json').write_text(json.dumps(scores))
