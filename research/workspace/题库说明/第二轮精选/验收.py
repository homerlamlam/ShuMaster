from pathlib import Path
from playwright.sync_api import sync_playwright,expect
import csv,collections,json,gzip,base64
p=Path(__file__).parent.resolve()
def read(n):return list(csv.reader((p/(n+'.csv')).open(encoding='utf-8-sig',newline='')))[1:]
a=read('逐题去向');b=read('../首轮筛选/保留清单');s=read('68专项总览')
x={r[5]:r for r in a};h={r[0]for r in read('../选题实证/优先复测明细')}
assert len(x)==len(a)==len(b)==19564 and len(s)==68
assert h=={r[5]for r in a if r[4]=='原13题'}
for r in b:
 t=x[r[0]]
 assert t[1]==r[6] and t[6]==r[9] and t[13]==r[40] and t[14]==(r[28] or r[26])
 assert all(t[j]for j in [7,8,9,10,11,12,13,14,24]),t[:9]
 if t[4]=='备选':
  y=x[t[18]]
  assert y[4] not in ('备选','待核') and [t[i]for i in (1,3,6,8)]==[y[i]for i in (1,3,6,8)]
for i,k in [(5,'任务'),(7,'盲评'),(8,'诊断')]:
 z=read(k+'精选')
 assert z==[r for r in a if r[3]==k and r[4]not in ('备选','待核')]
 assert len(z)==sum(int(t[i])for t in s)
assert sum(int(t[4])for t in read('适配任务'))==1342
f=p/'专项选题.html'
pack=json.loads(gzip.decompress(base64.b64decode(f.read_text('utf8').split('id="db">')[1].split('</script>')[0])))
assert len(pack[1])==19564 and [r[5]for r in pack[1]]==list(x)
print('data OK',flush=True)
with sync_playwright() as pw:
 for ch,w in [('chrome',1440),('msedge',390)]:
  br=pw.chromium.launch(channel=ch);pg=br.new_page(viewport=dict(width=w,height=920));bad=[]
  pg.on('pageerror',lambda e:bad.append(str(e)))
  pg.on('request',lambda r:bad.append(r.url) if not r.url.startswith('file:') else None)
  pg.goto(f.as_uri());pg.set_default_timeout(7000)
  expect(pg.locator('#count')).to_have_text('任务精选 · 990 条')
  pg.locator('#next').click();pg.locator('#prev').click()
  pg.locator('#tabs button').nth(1).click();expect(pg.locator('details')).to_have_count(13)
  pg.fill('#q','SS:453-49');expect(pg.locator('details')).to_have_count(1);pg.locator('summary').first.click()
  for t in s:
   pg.locator('#areas button',has_text=t[0]).click()
   pg.locator('#grid button',has_text=t[1]).click()
   n=next((int(t[k])for k in [5,7,8]if int(t[k])),int(t[3]))
   assert pg.locator('#count').inner_text().endswith('· '+str(n)+' 条'),t
   assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),t[1]
  assert not bad,bad
  print('passed',ch,w,68,flush=True);br.close()
