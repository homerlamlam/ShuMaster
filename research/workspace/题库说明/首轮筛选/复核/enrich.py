from audit import *
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from collections import Counter,defaultdict
X=json.load(gzip.open(T/'字段核查.json.gz','rt',encoding='utf8'))
Q=json.load(gzip.open(TMP/'signatures.json.gz','rt',encoding='utf8'))
# Correct workbook family aliases from actual file listings.
lists={};ss={}
for p in pref('SS','*.gz'):
 ver='verified' in p.name
 info=defaultdict(dict);names=defaultdict(list);mdata={}
 with tarfile.open(p,mode='r|gz') as tf:
  for m in tf:
   if not m.isfile():continue
   if m.name.endswith('/dataset.json'):mdata={str(x['id']):x for x in json.load(tf.extractfile(m))};continue
   if not m.name.endswith('.xlsx'):continue
   f=P(m.name);i=f.parent.name
   match=re.fullmatch(r'(?:(\d+)_.+_)?(input|answer|init|initial|golden)( *)\.xlsx',f.name)
   if not match:raise ValueError(str(f))
   z=tf.extractfile(m).read();num=match[1] or '1'
   info[i][num,int(match[2] in ('answer','golden'))]=(sha(z),flagfile(z))
   if not match[1] or match[3]:names[i].append(f.name)
   lists[str(f)]=sha(z)
 for i,x in mdata.items():
  r=X['SS:'+i];snap='复核版' if ver else '完整集'
  a=info[i];nums={n for n,b in a}
  both=[n for n in nums if all(a.get((n,b),('',0))[1] for b in [0,1])]
  same=sum(a[n,0][0]==a[n,1][0] for n in both)
  safe=len(both)-same
  filestr='、'.join(names[i])
  ss.setdefault(i,[]).append([snap,len(both),same,filestr])
  r[0]=f'{snap}工作簿结构齐全 {len(both)}/{len(nums)} 对，原样同字节 {same} 对，目标 {x["answer_position"]}'+('；异名 '+filestr if filestr else '')
  r[2]=''
  if ver:r[2]='复核版只有一组，需适配文件名和默认三次循环'+('，使用 initial/golden' if filestr else '，使用 init/golden')
  if not ver and (filestr or len(nums)!=3):r[2]='原文件名空格或用例数偏离默认 3 组，需按清单寻址'
  if re.search(r'\b(?:VBA|macros?)\b',x['instruction'],re.I):r[2]+='；题面提及宏，核实是否要求运行宏'
  r[2]=r[2].strip('；')
  r[3]='固定包中指令为空，无法定义交付' if not x['instruction'].strip() else ('没有不同字节的有效输入/参考对，无法确认可测变化' if not safe else '')
  if same and safe:r[2]+='；部分输入与答案同字节，须核对'
  r[10]=sha(sorted(a[n,0][0] for n in both))[:20]
  r[11]=sha((x['instruction'],sorted(a.values()),x['answer_position']))[:28]
print('ss',Counter(str(z[-1][1:3]) for z in ss.values()),flush=True)
(T/'表格文件核对.json').write_text(json.dumps(ss,ensure_ascii=False),'utf8')
# Parse imports via AST instead of matching narrative strings.
for i in M['SB']:
 v=TMP/'SB'/i/'verifier/test_outputs.py'
 if not v.exists():continue
 try:
  asts=ast.parse(read(v))
  deps=set()
  for a in ast.walk(asts):
   if isinstance(a,ast.Import):deps.update(k.name.split('.')[0] for k in a.names)
   if isinstance(a,ast.ImportFrom) and a.module:deps.add(a.module.split('.')[0])
  deps=','.join(sorted(deps-sys.stdlib_module_names))
 except SyntaxError:deps='语法待核'
 x=X['SB:'+i];x[8]=deps[:120];x[0]=x[0].split('；判分导入')[0]+('；判分导入 '+deps[:95] if deps else '')
# Equal template indicators are review cues only.
for u,v in X.items():
 if v[13]:v[9]='';v[12]=0
 if u.startswith('SS:') and v[3]:v[9]='';v[12]=0
 if u.startswith('SS:') and v[0].startswith('复核版') and 'expert' in R[u]['title'].lower():pass
 if u.startswith('WS:'):v[1]='WS·双语 '+u.split('/')[-1]
 if u.startswith('SK:'):v[1]='SK·技能 '+u.split('/')[-1]
 if u.startswith('SB:') and v[1].startswith('SB·') and v[1]!='SB·格鲁吉亚投资':v[1]=''
 if u.startswith('TB:'):v[1]=''
 if u.startswith('CM:'):v[1]='CM·输入预览 '+v[10][:12]
 if u.startswith('DC:'):v[1]='DC·网站 '+R[u]['title'].split(' · ')[0]
 if u.startswith('CAD:Code/'):v[1]='CAD·同零件类别 '+R[u]['title'].split(' · ')[0]
 if u.startswith('MS:') and '；无 f2p' in v[2]:v[2]=v[2].replace('无 f2p_tests 正例','f2p_tests 字段为空')
if len(X)!=len(R):raise ValueError('coverage')
# Include TAT-QA exact duplicates only when materials, query, scale and ground truth match.
g=defaultdict(list);qg=defaultdict(list);fg=defaultdict(list)
for u,v in X.items():
 if v[11]:g[v[11]].append(u)
 if v[9] and v[12]>=20:qg[v[9]].append(u)
 if v[1]:fg[v[1]].append(u)
duplicates={b:l[0] for l in g.values() for b in l[1:]}
same={b:next(x for x in l if x!=b) for l in qg.values() if len(l)>1 for b in l}
# Real and lexical similarity are not conflated. Compare word/character windows with automatic IDF.
for p in pref('CF','*.json'):
 if 'OpenFinData' not in str(p) or '信息安全' in p.stem:continue
 for n,x in enumerate(jd(p),1):
  i=p.stem+'/'+str(x.get('id',n))
  if i in M['CF']:Q['CF:'+i]=norm(x.get('question',''))[:1800]
for p in pref('CF','*.arrow'):
 for n,x in enumerate(pa.ipc.open_stream(p).read_all().to_pylist(),1):
  key='CF:'+p.parent.name+'/'+str(n)
  if key in X:Q[key]=norm(x['input'])[:1600]
# remove generic chart generation boilerplate; group by actual input image instead.
items=[u for u,s in Q.items() if len(s)>=20 and not u.startswith('CM:') and not X[u][3]]
def tk(s):
 out=[]
 for a in re.findall(r'[\u4e00-\u9fff]+|[^\W_]+',s):
  if '\u4e00'<=a[0]<='\u9fff':out.extend(a[i:i+2] for i in range(len(a)-1))
  else:out.append(a)
 return out
matrix=TfidfVectorizer(tokenizer=tk,token_pattern=None,lowercase=False,ngram_range=(1,2),min_df=1,max_df=0.10,sublinear_tf=True,dtype=np.float32).fit_transform(Q[i] for i in items)
print('tfidf',matrix.shape,flush=True)
near={};pairs=[];tr=matrix.T.tocsr()
for start in range(0,len(items),300):
 w=(matrix[start:start+300]@tr).tocsr()
 for n in range(w.shape[0]):
  i=start+n;u=items[i];beg,end=w.indptr[n:n+2]
  a=w.data[beg:end];ids=w.indices[beg:end]
  selected=ids[(ids>i)&(a>=.82)]
  if not selected.size:continue
  for j,val in zip(selected,a[(ids>i)&(a>=.82)]):
   v=items[j];val=min(1.,round(float(val),4))
   if X[u][9]==X[v][9]:continue
   pairs.append((u,v,val))
   for h,b in [(u,v),(v,u)]:
    if h not in near or val>near[h][1]:near[h]=(b,val)
print('near',len(near),len(pairs),len(duplicates),len(same),flush=True)
with gzip.open(T/'审计证据.json.gz','wt',encoding='utf8',compresslevel=4) as f:
 json.dump(dict(X=X,near=near,same=same,dup=duplicates,pairs=pairs,docs=len(items),tested=items,sklearn=sklearn.__version__),f,ensure_ascii=False)
