from grab import *
from playwright.sync_api import sync_playwright
a=tab('精选逐题验收.csv');b=tab('七项补缺逐条核对.csv');s=tab('68专项进度.csv')
assert len(a)==1342 and len(b)==5680 and len(s)==68
assert sum(int(x[3])for x in s)==1342 and sum(int(x[8])for x in s)==5680
assert all(sum(map(int,x[5:8]))==int(x[3])for x in s)
assert all(len(x[17])==64 for x in a)and all(len(x[9])==len(x[10])==64 for x in b)
assert all(x[4] and x[5]and x[6]for x in b)
with sync_playwright() as p:
 browser=p.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page()
 page.context.set_offline(True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(P('专项验收.html').resolve().as_uri())
 assert page.locator('nav button').count()==71
 for x in s:
  page.locator('[data-v="'+x[1]+'"]').evaluate('el=>el.click()')
  assert page.locator('#count').inner_text().startswith('共 '+str(int(x[3])+int(x[8]))+' 条'),x[1]
 page.locator('[data-v="13"]').click();assert page.locator('article').count()==13
 page.locator('#query').fill('SS:');assert page.locator('article').count()==6
 page.locator('[data-v="new"]').click();page.locator('#more').click();assert page.locator('article').count()==60
 page.set_viewport_size({'width':390,'height':820});assert page.evaluate('document.body.scrollWidth<=innerWidth')
 assert not errors,errors
 browser.close()
print('OK 68 + 13 + search + expand + mobile')
