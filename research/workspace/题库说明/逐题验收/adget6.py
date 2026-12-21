from sk4 import *
run([root('SCI')+'src/scicode/parse/parse.py',root('SCI')+'src/scicode/compare/cmp.py',root('AD')+'pyproject.toml'])
p=P('project6/ad.tar.gz')
if not p.exists():
 r=requests.get(root('AD').replace('github.com','codeload.github.com').replace('/blob/','/tar.gz/').rstrip('/'),timeout=100);r.raise_for_status();p.write_bytes(r.content)
print(p.stat().st_size)
