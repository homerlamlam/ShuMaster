from grab import *
from collections import Counter
from playwright.sync_api import sync_playwright
a=tab('1180题运行记录.csv');b=tab('四项主任务核对.csv');s=tab('68专项运行进度.csv')
assert len(a)==1180 and len(b)==3561 and len(s)==68 and len(set(x[0]for x in s))==8
assert {r[4]for r in a}=={r[4]for r in tab('精选逐题验收.csv')if r[7]=='静态核对'}
assert all(r[7]and r[8]and r[9]and r[10]and r[11]and r[14]for r in a)
assert all(len(r)==19 and all(P(n).exists()for n in r[16].split(' + ')) for r in a)
assert len(set(x[1]for x in b))==len(b)
assert sum(int(x[4])for x in s)==1180 and sum(int(x[3])for x in s)==1342
assert len({r[1]for r in a})==60
assert sum(x[8]=='旧交付复判'for x in a)==26
assert all(x[8]=='旧交付复判'for x in a if x[5]=='原13题')
assert sum(x[7]=='暂停单独计分'for x in a)==29
assert all(x[7]=='保留可复判' for x in a if x[8]=='隔离函数测试')
assert len([x for x in a if '双补丁及还原通过'in x[9]])==219
assert sum(1 for r in b if r[5]=='主任务候选')==545
assert len([r for r in b if r[5]=='限研究候选'])==2361
print('coverage checks OK')
with sync_playwright()as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page();page.context.set_offline(True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(P('运行验证.html').resolve().as_uri())
 def expect(btn,n):
  page.locator('[data-v="'+btn+'"]').evaluate('el=>el.click()')
  assert page.locator('#count').inner_text().startswith('共 '+str(n)+' 条'),(btn,n,page.locator('#count').inner_text())
 expect('all',1342);expect('current',1180)
 page.locator('#filter').select_option('暂停单独计分');assert page.locator('article').count()==29
 expect('13',13);expect('new',3708)
 page.locator('#more').click();assert page.locator('article').count()==60
 extra=Counter(x[0]for x in tab('七项补缺逐条核对.csv')if x[0]in ('SCI-09','IND-08','SEC-01'))
 for row in s:expect(row[1],int(row[3])+int(row[8])+extra[row[1]])
 expect('current',1180);page.locator('#query').fill('SB:bike-rebalance');assert page.locator('article').count()==1
 page.locator('summary').click()
 page.set_viewport_size({'width':390,'height':820})
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 assert not errors,errors
 browser.close()
print('offline UI 68 + search + filters + mobile OK')
