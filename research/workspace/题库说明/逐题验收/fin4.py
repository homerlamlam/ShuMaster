from grab import *
n='SAIFS-AiHub/FinAR-Bench'
p=P('AR4.json')
if not p.exists():
 j=requests.get('https://huggingface.co/api/datasets/'+n,timeout=40).json();p.write_text(json.dumps([n,j['sha'],[x['rfilename']for x in j['siblings']]]))
_,h,ls=json.loads(p.read_bytes())
def ar(s):return 'https://huggingface.co/datasets/'+n+'/blob/'+h+'/'+s
if __name__=='__main__':run([ar(s)for s in ls if not s.endswith('.pdf')and not s.startswith('.')])
