"""Regrade workbook copies only. Alternate filename is a diagnostic control only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json, shutil, csv, subprocess, sys, hashlib
import openpyxl

BASE=Path(__file__).resolve().parents[2]
APP=BASE/'ShuMaster-Candidates'
OUT=BASE/'题库说明/选题实证'
OLD=BASE/'ShuMaster/runs/web-20261220-083741-534802'
KEY='weighted-gdp-calc'
sys.path.insert(0,str(APP/'scripts'))
import official

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    source=APP/'source'/KEY
    verifier=source/'verifier/test_outputs.py'
    assert sha(verifier)==sha(OLD/'source'/KEY/'verifier/test_outputs.py')==sha(OUT/'上游快照/SkillsBench'/KEY/'verifier/test_outputs.py')
    variants=[('off','gdp.xlsx'),('on','gdp.xlsx'),('on','gdp_completed.xlsx')]
    def originals():return {f'{a}/{p}':sha(OLD/a/KEY/p) for a,p in variants}
    before=originals()
    assert before['on/gdp.xlsx']==sha(source/'environment/gdp.xlsx')
    rows=[]
    for arm,name in variants:
        delivery=OLD/arm/KEY/name
        book=openpyxl.load_workbook(delivery,data_only=False,read_only=True)
        formulas=sum(c.data_type=='f' for r in book['Task'] for c in r)
        book.close()
        with TemporaryDirectory()as temp:
            root=Path(temp)
            work=root/'work'/KEY
            work.mkdir(parents=True)
            shutil.copyfile(delivery,work/'gdp.xlsx')
            subprocess.run([str(OLD/'calculation/Scripts/python.exe'),'-I','-B',str(APP/'scripts/calc_sheets.py'),str(work/'gdp.xlsx')],check=True,timeout=100)
            score=official.verify(root,KEY,source=verifier.parent,python=OLD/'env/Scripts/python.exe')
            assert score['tests']==27
            if name=='gdp.xlsx':
                old=official.load(OLD/'verify'/arm/'checks'/KEY/'score.json')
                assert all(score[k]==old[k]for k in ('passed','tests','verifier'))
            row=[arm,name,'原交付' if name=='gdp.xlsx' else '仅诊断，将副本按指定文件名复验',formulas,score['passed'],score['tests'],sha(delivery)]
            print(row[:6],flush=True)
            rows.append(row)
    assert before==originals()
    with (OUT/'交付名称复查.csv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f)
        out.writerow('组别|原文件|操作|Task页公式格|通过数|测试数|原文件摘要'.split('|'))
        out.writerows(rows)

if __name__=='__main__':main()
