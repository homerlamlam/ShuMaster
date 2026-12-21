from native5 import *
out=root/'round';out.mkdir(exist_ok=True)
app=launch('xlsx');assert 'kingsoft'in app.Path.lower()
keep=app.Workbooks.Open(str(root/'probe.xlsx'),0,True)
try:
 for k,f,typ,b in jobs():
  if not k.startswith('WT:')or f!='gt_filepath':continue
  assert not guard(b)
  filename=k[3:]+'-g.xlsx';p=out/filename;tmp=out/('src-'+filename);tmp.write_bytes(b)
  book=app.Workbooks.Open(str(tmp),0,True)
  try:
   app.Calculate()
   book.SaveAs(str(p),51)
   print(k,p.stat().st_size,flush=True)
  finally:book.Close(False)
finally:
 keep.Close(False)
 if app.Workbooks.Count==0:app.Quit()
s=P('wt4.py').read_text(encoding='utf-8-sig').replace('wt4.jsonl','wt5.jsonl').replace('for p in (gold,init,blank):',"for p in (gold,init,blank,P('office5/round')/gold.name):")
P('wt5.py').write_text(s,encoding='utf8')
