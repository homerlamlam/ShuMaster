from sbom4 import *
from fin4 import ar
import zipfile,ast,collections
from decimal import Decimal
sys.path.insert(0,'deps4')
import pymupdf
out=[]
def put(n,k,title,why,grade,decision,reason,u,v):
 out.append([n,k,title,why,grade,decision,reason,u,v])
def packages(s):
 x=json.loads(raw4('SEC2B',s).read_bytes())
 return {(a['name'],a.get('versionInfo','')) for a in x.get('packages',[])if a.get('name')}
for s in paths:
 ref=next(t for t in files4('SEC2B')if t.startswith(s.split('/')[0]+'/Reference/'))
 a,b=packages(s),packages(ref);missing=b-a;extra=a-b
 def correct(m,e):return m==missing and e==extra
 ok=bool(a and b and a&b and (missing or extra))and correct(missing,extra)and not correct(set(),set())
 put('SEC-02','SBOM-QA:'+s,s,'对照同项目工具清单和 GitHub 依赖图，核名称及版本',f'工具 {len(a)}，参照 {len(b)}，同名同版本 {len(a&b)}，仅参照 {len(missing)}，仅工具 {len(extra)}','主任务候选'if ok else '暂缓', '仅按 SPDX 名称版本集合核对，不把命名或范围差异解释为漏洞。'+('空差分被拒绝'if ok else '无有效交集或差分，先核规范化'),url('SEC2B',s),url('SEC2B',ref))
b=raw4('PI4','score.py').read_bytes();assert hashlib.sha256(b).hexdigest()=='022102d1af72a478c1ced102a4ec42acf0e966297a2ecca952dd27a5087cbea0'
m=ast.parse(b);m.body=[a for a in m.body if isinstance(a,ast.FunctionDef)and a.name in ('score','cat_of','found')]
scope={};exec(compile(m,'PIIMark','exec'),scope)
for a in map(json.loads,raw4('PI4','data/test.jsonl').open('rb')):
 if a['lang']!='zh':continue
 i=a['id'];text=a['text'];gold=[(g['start'],g['end'])for g in a['gold']]
 def ok(sp):
  result=scope['score']([a],{i:sp})[0]
  return bool(result and result[0]['ok'])
 valid=all(0<=l<h<=len(text)for l,h in gold)
 x=[ok(s)for s in [gold,[],[(0,len(text))]]]
 put('SEC-03','PIIMark:'+str(i),str(a['scheme'])+' / '+str(a['slice']),'中文正例和相似非敏感文本配对，考查识别及误遮',f'参考 {len(gold)} 段，原评分函数对金标、空遮、全遮命中 {x}','限研究候选'if valid and x[0]and x[1]!=x[2] else '暂缓','CC BY-NC 4.0，仅非商业研究。正例全遮也可能通过，须搭配反例与正文保护，未入产品',url('PI4','data/test.jsonl'),url('PI4','score.py'))
pdf=zipfile.ZipFile(path(ar('pdf_data.zip')))
def rows(s):return [[x.strip()for x in l.strip('|').split('|')]for l in s.splitlines()if l.startswith('|')]
def num(s):return Decimal(s.replace(',','').strip())
for line in path(ar('test.txt')).open('rb'):
 a=json.loads(line);name='pdf_data/'+P(a['file_path']).name
 with pymupdf.open(stream=pdf.read(name),filetype='pdf')as doc:pages=len(doc)
 table=collections.defaultdict(set);valid=False
 for row in rows(a['table']):
  if len(row)!=3:continue
  if row[0]=='项目':valid='2023'in row[1]and '2022'in row[2];continue
  if valid:
   try:table[row[0]].add((num(row[2]),num(row[1])))
   except ArithmeticError:pass
 for x in a['instances']:
  expected=rows(x['ground_truth'])[2:];match=diff=0
  if x['task_type']=='fact':
   for r in expected:
    try:v=(num(r[1]),num(r[2]))
    except (ArithmeticError,IndexError):continue
    if table.get(r[0])=={v}:match+=1;diff+=v[0]!=v[1]
  ok=match==len(expected)==x['task_num']and diff>0 and pages>0
  put('FIN-07','FinAR:'+x['task_id'],x['company']+' · '+x['task'],'从中文合并报表取数，区分年度、报表口径和表格交付',f"{name} 可打开 {pages} 页，类型 {x['task_type']}。"+(f'结构表唯一逐项对应 {match}/{len(expected)}，交换两年会影响 {diff} 行'if x['task_type']=='fact'else f'存在 {len(expected)} 行答案，未复算推导'),'主任务候选'if ok else '暂缓','以原 XBRL 衍生表为输入，非 PDF 视觉判分。'+('原表数值与答案相符，反转年份可区分'if ok else '需核异名、重复项目或单独还原推导'),ar('test.txt'),ar('pdf_data.zip'))
def rc(n):return 'small/csv/'+n+'.csv'
def records(n):return list(csv.DictReader(raw4('RC4',rc(n)).open(encoding='utf-8-sig')))
A={r['payout_id']:r for r in records('payouts')};B={r['stmt_line_id']:r for r in records('bank_statements')}
labels={x['payout_id']:x['is_matchable']=='true'for x in records('labels_payout')}
G={(x['payout_id'],x['stmt_line_id'])for x in records('truth_payout_bank')if labels[x['payout_id']]}
omitted={i for i,j in G if i not in A};assert omitted=={x['payout_id']for x in records('labels_payout')if x['level']=='c'and x['is_matchable']=='true'}
G={(i,j)for i,j in G if i in A}
assert all(i in A and j in B for i,j in G)
def score(pred):
 hits=len(G&pred);return (hits/len(pred)if pred else 0,hits/len(G))
by=collections.defaultdict(list)
for j,x in B.items():by[x['reference'].split()[-1]if x['reference'].strip()else ''].append(j)
baseline={(i,by[x['payout_ref']][0])for i,x in A.items()if x['payout_ref']and len(by[x['payout_ref']])==1}
assert score(G)==(1,1)and score(set())==(0,0)
put('FIN-08','RecBench:small/payout_bank','支付结算单与银行流水核对（A/B）','原始配对任务只取公开结算单对应的 A/B 层，可区分误配与主动留空',f'{len(A)} 笔结算、{len(B)} 条流水、{len(G)} 对可匹配标签。引用末段唯一相等基线精确率、召回率 {tuple(round(v,5)for v in score(baseline))}，参考与空集已对照','待归类','排除未提供结算单的 C 层。真实财务配对场景的合成数据，整批仅计一个任务。未将比赛胜差专项自动改名，需核对应关系及资源成本',url('RC4',rc('payouts')),url('RC4',rc('truth_payout_bank')))
assert len(set(x[1]for x in out))==len(out)
P('gap4.json').write_text(json.dumps(out),encoding='utf8')
print(collections.Counter((x[0],x[5])for x in out))
