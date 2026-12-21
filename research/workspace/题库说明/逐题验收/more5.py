from swget5 import *
from qget import get,base as alpine,root
import requests
def source():
 d=requests.get('https://pypi.org/pypi/MarkupSafe/2.1.5/json',timeout=30).json()
 x=next(i for i in d['urls']if i['packagetype']=='sdist')
 p=get(x['url']);assert hashlib.sha256(p.read_bytes()).hexdigest()==x['digests']['sha256']
def community():
 p=root/'community.tar.gz';res=requests.get(alpine+'community/x86_64/APKINDEX.tar.gz',timeout=40);res.raise_for_status();p.write_bytes(res.content)
with cf.ThreadPoolExecutor(5)as pool:
 for t in [pool.submit(source),pool.submit(community)]+[pool.submit(wheel,n)for n in ['setuptools==69.5.1','pygments==2.18.0','openpyxl==3.1.5','et-xmlfile==2.0.0','typing-extensions==4.12.2','iniconfig==2.0.0','pyparsing==3.2.1','roman-numerals-py==3.1.0']]:
  if t.exception():print(str(t.exception())[:150])
