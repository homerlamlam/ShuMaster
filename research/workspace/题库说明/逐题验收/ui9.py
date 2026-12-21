import sys
from pathlib import Path as P
sys.path.insert(0,str(P('../../ShuMaster/scripts').resolve()))
import dashboard
from playwright.sync_api import sync_playwright
dest=P('preview9');dest.mkdir(exist_ok=True)
dashboard.build(dest,dict(rows=[],summary=dict(grouped={}),history={},clients={}))
with sync_playwright()as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 p=b.new_page();p.context.set_offline(True);errors=[]
 p.on('pageerror',lambda e:errors.append(str(e)))
 p.goto((dest/'index.html').resolve().as_uri())
 for width in [1250,390]:
  p.set_viewport_size(dict(width=width,height=850))
  for key,n in [('trial7',7),('trial18',18),('trial36',36),('office8',8),('dev8',8),('media8',8)]:
   p.locator('#topic').select_option(key)
   t=p.locator('article[data-form="'+key+'"]')
   assert not t.evaluate('x=>x.hidden')
   t.locator('details').evaluate("x=>x.open=true")
   assert t.locator('li').count()==n and t.text_content().count('考查能力')==n
   assert t.text_content().count('选题理由')==n
   print(width,n,t.is_visible(),p.evaluate('document.body.scrollWidth'))
   assert t.is_visible()and p.evaluate('document.body.scrollWidth<=innerWidth')
   assert str(n*2)+' 次' in t.text_content()
 assert not errors,errors
 b.close()
