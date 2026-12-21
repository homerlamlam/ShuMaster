from grab import *
from collections import Counter
from playwright.sync_api import sync_playwright
a=tab('748题逐题复验.csv');b=tab('判分问题复核.csv');s=tab('68专项逐题复验.csv');allrows=tab('1342题最新状态.csv')
assert len(a)==748 and len(b)==71 and len(s)==68 and len(set(x[0]for x in s))==8
ids=lambda rows:{r[4] for r in rows}
assert len(ids(a+b))==819 and ids(a)==ids(r for r in tab('1180题运行记录.csv')if r[7]=='保留待适配')
assert len(allrows)==len(ids(allrows))==1342 and ids(allrows)==ids(tab('精选逐题验收.csv'))
assert all(len(r)==19 and all(r[j].strip() for j in [4,7,8,9,10,11,12,14,15]) for r in a+b)
assert all(int(r[4])==sum(x[1]==r[1]for x in a)and int(r[5])==sum(x[1]==r[1]for x in b)for r in s)
assert sum('原13题'in r[5]for r in allrows)==13
assert sum(r[8]=='视频答案对照'and r[7]=='保留可复判'for r in a)==19
assert sum(r[8]=='Lean 内核'and r[7]=='暂停单独计分'for r in a)==19
assert sum(r[8]=='演示文件实开'for r in a)==18
assert sum(r[8]=='媒体实读'for r in a)==12
assert sum('401' in r[9]and r[4].startswith('AV:')for r in a)==43
assert sum(r[8]=='工作簿重算'for r in b)==8
assert all('DONE-0'in P('linux5/'+f+'.log').read_text()for f in ['collection','media','retryMedia','leanB','pairB','realB','realC','realD','realE','realF','realG','realH'])
print(Counter(r[7]for r in a),flush=True)
with sync_playwright()as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page();page.context.set_offline(True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(P('本轮验证.html').resolve().as_uri())
 def expect(btn,n):
  page.locator('[data-v="'+btn+'"]').evaluate('el=>el.click()')
  assert page.locator('#count').inner_text().startswith('共 '+str(n)+' 条'),(btn,n,page.locator('#count').inner_text())
 expect('all',1342);expect('current',748)
 page.locator('#filter').select_option('暂停单独计分');assert page.locator('article').count()==19
 expect('13',13);expect('new',71)
 page.locator('#more').click();assert page.locator('article').count()==60
 for row in s:expect(row[1],int(row[3]))
 expect('current',748);page.locator('#query').fill('WE:case-atomic-42922114a9a3');assert page.locator('article').count()==1
 page.locator('summary').click();assert 'minorGridlines'in page.locator('article').inner_text()
 page.set_viewport_size({'width':390,'height':820})
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 assert not errors,errors
 browser.close()
print('offline UI 68 + search + filters + mobile OK')
