from python6 import *
from ad6 import install
before=need.copy()
packages('go opentofu py3-sqlalchemy py3-beautifulsoup4 py3-soupsieve py3-coverage py3-pip')
newdeps=need-before
with cf.ThreadPoolExecutor(4)as pool:list(pool.map(dl,newdeps))
s=P('skrun6.py').read_text().split("if __name__")[0]
s=s.replace("a=base();keys={}","a=base();install(a,newdeps);keys={}").replace("P('skguest6.py').read_bytes()","P('skguest6.py').read_bytes().replace(b'signal.alarm(65)',b'signal.alarm(170)').replace(b\"'--tb=short'\",b\"'--tb=short','-x'\").replace(b'500000000',b'1550000000')").replace("boot(a,name,1900,1600)","boot(a,name,2000,1700)")
exec(s)
batch([(r[0],r[2])for r in rows if r[0].split('/')[-1]in ['go-cache-hot','go-concurrency-patterns','terraform-testing','beautifulsoup-parsing','python-anti-patterns','sqlalchemy-orm-patterns','asyncio-patterns']],'retrySK6')
