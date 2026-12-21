from pathlib import Path as P
s=P('skrun6.py').read_text().split("if __name__")[0].replace("P('skguest6.py').read_bytes()","P('skguest6.py').read_bytes().replace(b'alarm(65)',b'alarm(650)').replace(b\"'--tb=short'\",b\"'--tb=no'\").replace(b'if report.passed and report.when',b'if report.when==\\x27call\\x27:print(report.nodeid,report.outcome,flush=True,file=sys.__stdout__)\\n  if report.passed and report.when')")
exec(s)
batch([(x[0],x[2])for x in rows if x[0].endswith('python-anti-patterns')],'boltons6')
