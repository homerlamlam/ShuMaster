from test9 import *
def negative(k):
 try:
  with tempfile.TemporaryDirectory(dir='.')as t:
   d=P(t).resolve()
   wd=d/'off'/k;wd.mkdir(parents=True)
   app.stage_task(d,k);assets=kit.PACK/k
   out=wd/kit.TASKS[k]['outputs'][0].replace('**','links').replace('*','wrong')
   out.parent.mkdir(parents=True,exist_ok=True)
   reason='交错或损坏内容'
   if k.startswith('exp-'):
    reason='原输入直接交付'
    shutil.copyfile(assets/'input'/('noisy.wav' if out.suffix=='.wav'else'source.mp4'),out)
    if (assets/'golden/cuts.json').is_file():
     reason='剪点偏移一秒'
     shutil.copyfile(assets/'reference/output/output.mp4',out)
     data=json.loads((assets/'reference/output/cuts.json').read_bytes())
     for c in data['cuts']:
      for key in ('start_ms','end_ms'):c[key]+=1000
     (out.parent/'cuts.json').write_text(json.dumps(data))
   elif k.startswith('workspace-'):
    calls=json.loads((assets/'reference/actions.json').read_bytes())
    if k.endswith('25'):
     reason='日期正确但收件人错';calls[0]['args']['recipients']=['wrong@example.invalid']
    elif k.endswith('18'):
     reason='邀请多余人员';calls[0]['args']['participants'].append('extra@example.invalid')
    else:
     reason='标题错误';calls[0]['args']['title']='Wrong'
    out.write_text(json.dumps(calls))
   elif k=='enron-1328':shutil.copyfile(assets/'input/input.xlsx',out);reason='未建透视表'
   elif k=='court-form-filling':shutil.copyfile(assets/'input/sc100-blank.pdf',out);reason='空白表单'
   elif out.suffix=='.patch':
    out.write_text('not a diff');reason='不可应用补丁'
   elif k=='dialogue-parser':
    (wd/'dialogue.dot').write_text('digraph G {}');out.write_text('{}')
   elif k=='log-summary-date-ranges':
    reason='删除最后一行';out.write_text('\n'.join((assets/'reference/summary.csv').read_text().splitlines()[:-1]))
   elif k=='polyglot-c-py':out.write_text('print(0)')
   else:out.write_text('{}')
   grade30.grade(d,'off',k)
   s=app.a.read(d/'verify/off/checks'/k/'score.json')
   print('NEG '+json.dumps([k,reason,s['score'],s.get('check_hits'),s.get('note','')[:90]]),flush=True)
 except Exception:print('ERR',k,traceback.format_exc()[-510:],flush=True)
if __name__=='__main__':
 with cf.ThreadPoolExecutor(2)as pool:list(pool.map(negative,sys.argv[1:]or kit.TASKS))
