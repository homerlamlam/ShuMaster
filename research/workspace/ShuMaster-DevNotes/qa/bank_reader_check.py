"""Offline file navigation and filtering. No external URLs are allowed."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import re

NOTES=Path(__file__).resolve().parents[1]
BANK=NOTES.parent/'题库说明'
FIRST=BANK/'首轮筛选/首轮筛选逐题检索.html'
REVIEW=BANK/'选题实证/选题复核.html'
SHOTS=NOTES/'output/playwright'

def run(browser,channel,width):
    errors=[];calls=[]
    context=browser.new_context(viewport={'width':width,'height':980 if width>1000 else 844},locale='zh-CN')
    context.route(re.compile('^https?://'),lambda route:route.abort())
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda req:calls.append(req.url))
    page.set_default_timeout(12000)
    def shot(name):
        page.evaluate('window.scrollTo(0,0)')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (channel,width,name)
        if channel=='chrome' and width in (390,1440):
            page.screenshot(path=SHOTS/f'bank-{name}.png')
    q=page.locator('#query')
    n=page.locator('#count')
    page.goto(FIRST.as_uri())
    expect(n).to_have_text('匹配 143,752 条',timeout=35000)
    shot('after' if width==1440 else 'first-mobile')
    page.locator('[data-cut="3"]').click()
    expect(n).to_have_text('匹配 771 条')
    page.locator('#reset').click()
    q.fill('SS:55224')
    expect(n).to_have_text('匹配 1 条')
    page.locator('summary').first.click()
    expect(page.locator('#list details[open]')).to_contain_text('淘汰依据')
    page.locator('#reset').click()
    source=page.locator('#source')
    source.select_option('OQ')
    expect(n).to_have_text('匹配 0 条')
    expect(page.locator('#list')).to_contain_text('待授权')
    page.locator('#reset').click()
    page.locator('a[href*="选题复核"]').click()
    expect(n).to_have_text('复测建议 · 13 道')
    expect(page.locator('summary')).to_have_count(13)
    shot('review' if width==1440 else 'mobile')
    for label,num in [('SkillsBench',7),('SpreadsheetBench',6)]:
        source.select_option(label=label)
        expect(n).to_have_text(f'复测建议 · {num} 道')
    page.locator('#clear').click()
    page.locator('[data-n="1"]').click()
    expect(n).to_have_text('本机实测 · 6 道')
    expect(page.locator('#list tr td:first-child')).to_have_count(12)
    shot('trial' if width==1440 else 'trial-mobile')
    for uid,desc in [('SS:146-49','65/65'),('SS:433-47','上限 520'),('SS:178-22','无效配对'),('SS:453-49','3/3')]:
        q.fill(uid)
        expect(page.locator('summary')).to_have_count(1)
        expect(page.locator('#list')).to_contain_text(desc)
        expect(page.locator('#list tbody tr')).to_have_count(2)
        page.locator('#clear').click()
        expect(page.locator('summary')).to_have_count(6)
    for j,count in [(2,'771'),(3,'130'),(4,'2,211')]:
        page.locator(f'[data-n="{j}"]').click()
        expect(n).to_contain_text('· '+count+' 道')
    page.locator('[data-n="5"]').click()
    expect(n).to_have_text('技能题补核 · 11 道')
    q.fill('weighted-gdp-calc')
    expect(page.locator('summary')).to_have_count(1)
    expect(page.locator('summary')).to_contain_text('10/27')
    page.locator('[data-n="4"]').click()
    source.select_option(label='WordEval')
    expect(n).to_have_text('所有已核 · 642 道')
    page.locator('#nav1 button').last.click()
    expect(page.locator('summary')).to_have_count(12)
    page.locator('#clear').click()
    q.fill('不存在的题号99999999')
    expect(page.locator('#zero')).to_be_visible()
    page.locator('#clear').click()
    assert not errors,errors
    assert calls==[FIRST.as_uri(),REVIEW.as_uri()],calls
    print('PASS',channel,width,'2 offline files, 0 external requests')
    context.close()

if __name__=='__main__':
    with sync_playwright() as pl:
        for channel in ('chrome','msedge'):
            browser=pl.chromium.launch(channel=channel)
            try:
                for width in (1440,390):
                    run(browser,channel,width)
            finally:
                browser.close()
