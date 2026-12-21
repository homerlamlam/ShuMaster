from rules import *
# Match local dependencies through paths and package metadata. No third-party validators are launched.
bench=ROOT/'runs'/'web-20261220-083741-534802'/'env'/'Lib'/'site-packages'
apps=set('docker node ffmpeg lean conda harbor enroot java soffice winword excel powerpnt'.split())
probes=sorted(apps|{s for a in cfg.values() for s in a[5].split()}|{t for i,x in X.items() if i.startswith('SB:') for t in x[8].split(',') if t.isidentifier()})
def probe(s):
 if s in apps:
  app=shutil.which(s)
  if not app and s in ('excel','winword','powerpnt','soffice'):
   import winreg
   for reg in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
    for bit in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
     try:
      with winreg.OpenKey(reg,r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths'+'\\'+s+'.exe',0,winreg.KEY_READ|bit) as f:
       p=winreg.QueryValueEx(f,'')[0].strip('"')
       if P(p).is_file():app=p
     except OSError:pass
  return '应用路径可见' if app else '未检出'
 if s=='python':return '系统 '+platform.python_version()
 hits=[]
 if any((bench/(s+t)).exists()for t in ('','.py','.pyd')):hits.append('旧评测环境')
 try:
  if importlib.util.find_spec(s):hits.append('当前 Python')
 except (ValueError,ModuleNotFoundError):pass
 return '和'.join(hits) if hits else '未检出'
if __name__=='__main__':
 dat={s:probe(s) for s in probes}
 (T/'本机环境.json').write_text(json.dumps(dat,ensure_ascii=False,indent=2),'utf8')
 with ExitStack() as stack:
  save=writer(stack,'复核/证据/来源文件指纹.csv',['来源','取证范围','相对路径','字节数','SHA256','对应文件或目录'])
  for p in sorted((TMP/'docs').rglob('*')):
   if not p.is_file():continue
   k,*path=p.relative_to(TMP/'docs').parts
   f='/'.join(path)
   url=hfref(k[3:])+up.quote(f) if k.startswith('hf-') else link(k,f)
   save([k.removeprefix('hf-'),'项目与数据卡',f,p.stat().st_size,h(p.read_bytes()),url])
  for dr,key in [('SB','SB'),('data/TB','TB'),('data/AV','AV'),('data/FV','FV')]:
   for p in sorted((TMP/dr).rglob('*')):
    if not p.is_file() or p.stat().st_size>5000000:continue
    f=('tasks/' if key=='SB' else '')+p.relative_to(TMP/dr).as_posix()
    if f in tree(key):save([key,'任务文件',f,p.stat().st_size,h(p.read_bytes()),link(key,f)])
  for p in [F/'全部逐题与样本.csv',P('../../SkillsBench候选题.csv'),F/'专项覆盖.csv',F/'来源覆盖.csv',T/'审计证据.json.gz']:
   save(['本地','筛选底稿',p.as_posix(),p.stat().st_size,h(p.read_bytes()),''])
 print({s:dat[s] for s in sorted(apps)})
 for k in ['SS','WE','SAB','SW','MS','SB','AV','FV','PR','WS','TAT','CM','SK','WT','TP','GD','TB','AD','CF','PP']:
  ids=[i for i,x in X.items() if i.startswith(k+':') and not x[9]]
  if ids:print(k,len(ids))
