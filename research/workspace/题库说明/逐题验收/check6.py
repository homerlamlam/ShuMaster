from grab import *
from collections import Counter
from playwright.sync_api import sync_playwright
a=tab('655题项目复验.csv');b=tab('既有问题复验.csv');s=tab('68专项项目进度.csv');full=tab('1342题项目状态.csv')
ids=lambda rows:{r[4]for r in rows}
assert len(ids(a+b))==len(a)+len(b)==802 and len(a)==655 and ids(a)==ids([r for r in tab('748题逐题复验.csv')if r[7]=='保留待适配'])
assert len(s)==68 and len({x[0]for x in s})==8 and sum(int(x[11])for x in s)==151
assert len(ids(full))==len(full)==1342 and ids(full)==ids(tab('1342题最新状态.csv'))
for r in a+b:
 assert len(r)==19 and all(r[7:11])and r in full
 for f in r[16].split(' + '):assert P(f).is_file(),f
for row in s:
 for i,q in enumerate([full,a,b]):assert int(row[3+i])==sum(r[1]==row[1]for r in q)
assert Counter(r[7]for r in a)=={'保留待适配':569,'保留待复核':53,'保留可复判':20,'暂停单独计分':13}
print('CSV OK')
with sync_playwright()as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page();page.context.set_offline(True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(P('项目复验.html').resolve().as_uri())
 def expect(btn,n):
  page.locator('[data-v="'+btn+'"]').evaluate('el=>el.click()')
  assert page.locator('#count').inner_text().startswith('共 '+str(n)+' 条'),(btn,n,page.locator('#count').inner_text())
 expect('all',1342);expect('current',655)
 page.locator('#filter').select_option('暂停单独计分');assert page.locator('article').count()==13
 expect('13',13);expect('new',147)
 page.locator('#more').click();assert page.locator('article').count()==60
 for row in s:expect(row[1],int(row[3]))
 expect('current',655);page.locator('#query').fill('SB:court-form-filling');assert page.locator('article').count()==1
 page.locator('summary').click();assert '47/47'in page.locator('article').inner_text()
 page.set_viewport_size({'width':390,'height':820})
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 assert not errors,errors
 browser.close()
print('offline UI 68 + search + filters + mobile OK')
