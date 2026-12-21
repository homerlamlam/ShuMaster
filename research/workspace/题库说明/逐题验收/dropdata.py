from grab import *
p=P('drop.txt')
if not p.exists():
 j=requests.get('https://huggingface.co/api/datasets/ucinlp/drop',timeout=20).json()
 s=next(a['rfilename'] for a in j['siblings']if 'validation'in a['rfilename']and a['rfilename'].endswith('parquet'))
 p.write_text('https://huggingface.co/datasets/ucinlp/drop/blob/'+j['sha']+'/'+s)
run([p.read_text()])
