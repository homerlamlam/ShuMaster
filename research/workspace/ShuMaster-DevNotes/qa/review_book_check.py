"""Before/after using copies of workbook evidence. Omit actual prompts, responses and logs."""
import sys, shutil, importlib.util, tempfile, hashlib, json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE=Path(__file__).resolve().parents[2]
NOTES=BASE/'ShuMaster-DevNotes'
PRIOR=BASE/'ShuMaster'
NEW=BASE/'ShuMaster-Candidates'
SRC=PRIOR/'runs/web-20261220-083741-534802'
KEY='weighted-gdp-calc'
sys.path.insert(0,str(NEW/'scripts'))

def create(root,app):
    spec=importlib.util.spec_from_file_location('local_review',app/'scripts/review.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (root/'report').mkdir(parents=True)
    def copy(sub,label):
        p=root/sub/label
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SRC/sub/label,p)
    copy('source/'+KEY+'/environment','gdp.xlsx')
    task=dict(task=KEY)
    for arm,n in [('on',10),('off',27)]:
        copy(arm+'/'+KEY,'gdp.xlsx')
        copy(f'verify/{arm}/work/{KEY}','gdp.xlsx')
        message='本页仅演示文件核对，文字回复和用量为示例。'
        t=root/'trace'/arm/(KEY+'.jsonl')
        t.parent.mkdir(parents=True)
        t.write_text(json.dumps(dict(type='result',result=message)),'utf8')
        prompt=(app/'cards'/f'{KEY}.md').read_text('utf8').split('---',2)[-1].strip()
        t=root/'preflight'/arm/(KEY+'.json')
        t.parent.mkdir(parents=True)
        t.write_text(json.dumps(dict(prompt=prompt)),'utf8')
        task[arm]=dict(continuous=n*100/27,prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                       reads='示例已省略',seconds=60,total=10000)
    copy('on/'+KEY,'gdp_completed.xlsx')
    module.build(root,[task],{KEY:'加权 GDP · 文件核对示例'})
    [out]=(root/'report').glob('review-*/q1.html')
    [offer]=out.parent.glob('*.bin')
    assert offer.read_bytes()==(root/'on'/KEY/'gdp_completed.xlsx').read_bytes()
    return out

def run():
    with tempfile.TemporaryDirectory()as temp,sync_playwright()as pw:
        for app,label in [(PRIOR,'before'),(NEW,'after')]:
            file=create(Path(temp).resolve()/label,app)
            for name in ['chrome','msedge']:
                browser=pw.chromium.launch(channel=name)
                try:
                    for width in [1440,390]:
                        tab=browser.new_page(viewport={'width':width,'height':940},locale='zh-CN')
                        calls=[]
                        tab.on('request',lambda r:calls.append(r.url))
                        tab.goto(file.as_uri())
                        expect(tab.locator('a[download]')).to_have_count(1)
                        expect(tab.locator('.workbook')).to_have_count(2 if label=='after' else 0)
                        if label=='after':
                            expect(tab.locator('.workbook').first).to_contain_text('与原始输入不同')
                            expect(tab.locator('.workbook').last).to_contain_text('与原始输入相同')
                            expect(tab.locator('.workbook').last).to_contain_text('另存')
                        assert tab.evaluate('document.documentElement.scrollWidth<=innerWidth')
                        if name=='chrome' and width==1440:
                            tab.screenshot(path=NOTES/'output/playwright'/('gdp-'+label+'.png'))
                        assert calls==[file.as_uri()]
                        tab.close()
                        print('PASS',label,name,width,flush=True)
                finally:browser.close()
if __name__=='__main__':run()
