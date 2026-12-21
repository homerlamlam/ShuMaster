from playwright.sync_api import sync_playwright
from pathlib import Path as P
import json,csv
with sync_playwright()as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 p=b.new_page()
 p.context.set_offline(True)
 errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.goto(P('四卷验收.html').resolve().as_uri())
 for width in (390,1250):
  p.set_viewport_size(dict(width=width,height=790))
  for i,n in enumerate([36,8,8,8]):
   p.locator('button').nth(i).click()
   assert p.locator('article').count()==n
   p.locator('details').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
   assert p.evaluate('document.body.scrollWidth<=innerWidth') and '已接入' in p.locator('#status').text_content()
 assert not errors,errors
 print('offline HTML OK')
 b.close()
rows=list(csv.reader(P('四卷逐题验收.csv').open(encoding='utf-8-sig')))[1:]
assert len(rows)==len(set(r[1]for r in rows))==37
assert all(all(r)for r in rows)
print('CSV 37/37')
