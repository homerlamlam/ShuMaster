from safe5 import *
import subprocess,winreg
def paths(exe):
 out=set()
 for name in ('ProgramFiles','ProgramFiles(x86)','ProgramW6432'):
  if name not in os.environ:continue
  folder=P(os.environ[name])/'Microsoft Office'
  if folder.exists():out.update(folder.rglob(exe))
 for hive in [winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE]:
  for mask in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
   try:
    with winreg.OpenKey(hive,'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\'+exe,0,winreg.KEY_READ|mask)as reg:
     p=P(winreg.QueryValue(reg,None).strip('"'))
     if p.is_file()and p.name.lower()==exe.lower():out.add(p)
   except OSError:pass
 return out
def signed(p):
 env=dict(os.environ,OFFICE_EXE=str(p.resolve()))
 s='''$v=Get-AuthenticodeSignature -LiteralPath $env:OFFICE_EXE
 if($v.Status -eq "Valid" -and $v.SignerCertificate.Subject -match "O=Microsoft Corporation,"){exit 0};exit 1'''
 return subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',s],env=env,timeout=50).returncode==0
def audit(suffix,exe):
 valid=[p for p in paths(exe)if signed(p)]
 print(json.dumps([suffix,'installed',[str(p)for p in valid]]),flush=True)
 if not valid:return
 app=launch(suffix)
 try:
  real=P(app.Path)/exe
  if not any(real.samefile(p)for p in valid):raise RuntimeError('COM provider mismatch')
  assert app.AutomationSecurity==3
  for k,f,kind,b in jobs():
   if kind!=suffix:continue
   try:
    if guard(b):print(json.dumps([k,f,'isolated']),flush=True);continue
    with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True)as tmp:
     p=P(tmp)/('raw.'+kind);p.write_bytes(b)
     res=probe(app,kind,p,k)
     if kind=='docx'and k.startswith('WE:'):
      from render5 import render,diff
      pages=render(app,b,p)
      res['repeat']=diff(pages,render(app,b,p))
     print(json.dumps([k,f,'native',res]),flush=True)
   except Exception as e:print(json.dumps([k,f,'error',type(e).__name__]),flush=True)
 finally:
  if getattr(app,{'docx':'Documents','xlsx':'Workbooks','pptx':'Presentations'}[suffix]).Count==0:app.Quit()
if __name__=='__main__':
 for kind,exe in [('docx','WINWORD.EXE'),('xlsx','EXCEL.EXE'),('pptx','POWERPNT.EXE')]:audit(kind,exe)
