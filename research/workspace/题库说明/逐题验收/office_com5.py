from pathlib import Path as P
import sys,json,os,win32com.client as com,pythoncom,gc
sys.path[:0]=['pkg','deps4']
import openpyxl,docx,pptx
root=P('office5').resolve();root.mkdir(exist_ok=True)
def create():
 w=openpyxl.Workbook();w.active['A1']='=1+2';w.save(root/'probe.xlsx')
 a=docx.Document();a.add_paragraph('ShuMaster 2026 复核');a.save(root/'probe.docx')
 p=pptx.Presentation();p.slides.add_slide(p.slide_layouts[1]).shapes.title.text='ShuMaster';p.save(root/'probe.pptx')
def launch(k):
 app=com.DispatchEx({'docx':'Word','xlsx':'Excel','pptx':'PowerPoint'}[k]+'.Application')
 print(k,app.Path,app.Version,flush=True)
 try:app.DisplayAlerts=1 if k=='pptx'else 0
 except Exception:pass
 try:app.AutomationSecurity=3
 except Exception:pass
 if k=='xlsx':
  try:app.AskToUpdateLinks=False
  except Exception:pass
 return app
def probe(k):
 a=launch(k)
 try:
  p=str(root/('probe.'+k))
  if k=='docx':
   d=a.Documents.Open(p,False,True,False);print(d.Content.Text,d.ComputeStatistics(2));d.Close(0)
  if k=='xlsx':
   b=a.Workbooks.Open(p,0,True);a.Calculate();print(b.Worksheets(1).Cells(1,1).Value);b.Close(False)
  if k=='pptx':
   b=a.Presentations.Open(p,True,False,False);print(b.Slides.Count);b.Close()
 finally:a.Quit()
if __name__=='__main__':
 create()
 for k in ('xlsx','docx','pptx'):
  try:probe(k)
  except Exception as e:print(type(e).__name__,str(e)[:210],flush=True)
