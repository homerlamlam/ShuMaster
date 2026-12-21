import sys
from pathlib import Path as P
sys.path.insert(0,str(P('../../ShuMaster/scripts').resolve()))
import dashboard
from playwright.sync_api import sync_playwright
dest=P('preview8');dest.mkdir(exist_ok=True)
dashboard.build(dest,dict(rows=[],summary=dict(grouped={}),history={},clients={}))
with sync_playwright()as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 p=b.new_page();p.context.set_offline(True);errors=[]
 p.on('pageerror',lambda e:errors.append(str(e)))
 p.goto((dest/'index.html').resolve().as_uri())
 for width in [1250,390]:
  p.set_viewport_size(dict(width=width,height=850))
  for n in (7,18):
   p.locator('#topic').select_option('trial'+str(n))
   t=p.locator('article[data-form="trial'+str(n)+'"]')
   assert not t.evaluate('x=>x.hidden')
   t.locator('details').evaluate("x=>x.open=true")
   assert t.locator('li').count()==n and t.text_content().count('考查能力')==n
   assert t.text_content().count('选题理由')==n
   print(width,n,t.is_visible(),p.evaluate('document.body.scrollWidth'))
 if P('第三方组卷.html').exists():
  p.goto(P('第三方组卷.html').resolve().as_uri())
  for i,n in enumerate([7,18,36,8,8,8]):
   p.locator('button').nth(i).click()
   assert p.locator('article').count()==n
  assert p.evaluate('document.body.scrollWidth<=innerWidth')
  print('6 papers checked')
 assert not errors,errors
 b.close()
