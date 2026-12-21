from sk4 import *
import ast
base=root('PP')
files=['main.py','generate_ppt.py','src/dataset.py','src/pptx_check.py','src/ppt_reader.py','src/utils.py','src/evaluate.py']
for r in R:
 if not r[5].startswith('PP:'):continue
 if 'Edit_PPT_template'in r[5]:files.append('long_slides/'+r[5].split('_')[-1]+'.pptx')
 for l in path(r[13]).read_text().splitlines():
  if not l.strip():continue
  for op in ast.walk(ast.parse(json.loads(l)['Feasible API sequence'].strip())):
   if isinstance(op,ast.Call)and getattr(op.func,'id','')=='insert_picture':
    arg=ast.literal_eval(op.args[0])
    files.extend(q for q in tree['PP'][1]if P(q).stem==arg and P(q).suffix.lower()in ['.png','.jpg','.jpeg'])
if __name__=='__main__':
 run([base+f for f in set(files)])
 print(len(set(files)))
