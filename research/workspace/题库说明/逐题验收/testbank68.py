from pathlib import Path as P
import csv,json,collections
from playwright.sync_api import sync_playwright
out=P('../专项题库初版').resolve()
def tab(p):return list(csv.DictReader(p.open(encoding='utf-8-sig',newline='')))
a=tab(out/'68专项覆盖.csv');t=tab(out/'全部候选与留档.csv');assert len(t)==len(set(r['题号'] for r in t))==4403
assert len(a)==68 and len(set(i['领域']for i in a))==8
for r in a:
 p=out/r['专项文件'];d=json.loads(p.with_suffix('.json').read_bytes());assert len(tab(p))==len(d)==int(r['已有记录'])>0
 for b in d:
  assert (out/b['原件']).exists() and b['题面或任务说明'] and b['考查能力'] and b['评分依据'] and b['选题理由'] and b['编号']==r['编号'],b['题号']
  if b['参考文件']:assert (out/b['参考文件']).exists()
print('files OK',flush=True)
with sync_playwright() as pl:
 browser=pl.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page();page.context.set_offline(True);errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto((out/'专项题库.html').as_uri())
 assert page.locator('nav button').count()==68,errors
 for i,x in enumerate(a):
  page.locator('nav button').nth(i).evaluate('el=>el.click()')
  assert x['编号'] in page.locator('h2').inner_text() and page.locator('article').count()>0
 page.locator('#q').fill('workspace-18');assert page.locator('nav button').count()==1
 page.locator('#q').fill('');page.locator('main>details>summary').click()
 page.locator('#demo').click()
 page.wait_for_function('lines.length===137')
 assert page.evaluate('lines.slice(1).filter(r=>r[7]!=="").length')==48
 assert page.evaluate('lines.slice(1).reduce((s,r)=>s+r[8],0)')==68
 assert page.evaluate('lines.slice(1).filter(r=>r[5]==="FIN-03").every(r=>r[7]==="")')
 page.locator('#files').set_input_files(str(P('../../ShuMaster/runs/web-20261220-083741-534802/report/results.json').resolve()))
 page.wait_for_function('lines.length===137 && lines.slice(1).reduce((s,r)=>s+r[8],0)===50',timeout=5000)
 with page.expect_download() as got:page.locator('#save').click()
 assert len(tab(got.value.path()))==136
 page.set_viewport_size(dict(width=390,height=820))
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 assert not errors,errors
 print('68 tabs, search, 2 historical runs, real pro report import, 136 exported rows, mobile OK')
 browser.close()
