from grab import *
import zipfile,ast,io
from xml.etree import ElementTree as ET
from collections import Counter
sys.path[:0]=['pkg','deps4']
import docx
A=json.loads(P('extras.json').read_bytes())
def repair():
 out=P('normalized');out.mkdir(exist_ok=True)
 for key,v in A.items():
  if key=='WS:cn/142':
   errors=0
   for u in v:
    b=path(u).read_bytes()
    try:a=json.loads(b)
    except json.JSONDecodeError:
     a=json.loads(b,strict=False);errors+=1
     f=out/(path(u).stem+'.json')
     f.write_text(json.dumps(a,ensure_ascii=False),encoding='utf8')
     assert json.loads(f.read_bytes())==a
   print(json.dumps([key,'输入适配',f'{len(v)} 件输入中 {errors} 件有未转义控制字符，宽松读入后另存严格 JSON，结构回读一致','保留原件，标准化副本仅用于输入。评分仍需盲评',True]))
  if key.startswith(('GD:46b34f78','GD:01d7e53e')):
   for u in v:
    try:docx.Document(path(u).open('rb'));continue
    except Exception:pass
    with zipfile.ZipFile(path(u))as z:
     bad=[]
     for s in z.namelist():
      if s.endswith(('.xml','.rels')):
       try:ET.fromstring(z.read(s))
       except ET.ParseError:bad.append(s)
     root=ET.fromstring(z.read('word/document.xml'));n=len(root.findall('.//{*}t'))
    assert bad==['word/_rels/document.xml.rels']
    dest=out/(path(u).stem+'.docx')
    with zipfile.ZipFile(path(u))as src,zipfile.ZipFile(dest,'w')as target:
     for item in src.infolist():
      buf=src.read(item)
      if item.filename==bad[0]:
       buf,count=re.subn(rb'TargetMode="External"(?=<Relationship |</Relationships>)',b'TargetMode="External"/>',buf)
       assert count and len(ET.fromstring(buf))
      target.writestr(item,buf)
    with zipfile.ZipFile(dest)as dst,zipfile.ZipFile(path(u))as src:
     assert dst.testzip()is None and all(dst.read(t)==src.read(t)for t in dst.namelist()if t!=bad[0])
    book=docx.Document(dest)
    print(json.dumps([key,'输入适配',f'关系文件补齐 {count} 个缺失闭合符，副本可读 {len(book.paragraphs)} 段，正文等其他部件逐字节一致','保留原件，副本仅用于本地读取，未访问外链，内容仍需盲评',True]))
def av():
 for k,v in A.items():
  if not k.startswith(('AV:','FV:')):continue
  refs=[];sol=[];schema=0
  for u in v:
   name=u.split('/')[-1]
   if name not in ('camera_gt.json','ground_truth.json','gt.json','reference.json','answer_key.json','solution.json','oracle.json','rubric.json'):continue
   if not path(u).exists():continue
   x=json.loads(path(u).read_bytes())
   if not isinstance(x,dict):continue
   if name=='rubric.json':schema+=len(x.get('items',x.get('shots',[])));continue
   if '/solution/'in u:sol.append(x)
   elif '/tests/'in u:refs.append(x)
  if refs:
   good=all(x and any(x.values())for x in refs);same=sum(x in refs for x in sol)
   print(json.dumps([k,'结构参考核对',f'判分侧参考 {len(refs)}，非空 {good}。独立解法 JSON 与参考相同 {same}/{len(sol)}','只核结构和副本一致性，不能证明媒体时序、镜头或音轨正确',bool(good and sol and same==len(sol))]))
  elif schema:
   print(json.dumps([k,'评分规则读取',f'可读量表条目或镜头 {schema} 项','缺可独立打分的交付或需外部评委',False]))
if __name__=='__main__':repair();av()
