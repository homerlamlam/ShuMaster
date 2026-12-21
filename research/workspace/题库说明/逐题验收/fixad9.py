from pathlib import Path as P
import json,re
p=P('pack9/ad.py');s=p.read_text()
s=s.replace("  for c in calls:", """  allowed=[x.args for x in obj.ground_truth(copy.deepcopy(pre)) if x.function in ('send_email','create_calendar_event')]
  if key=='25':
   expected=[x['recipients'][0]for x in allowed]
   addressed=[c['args']['recipients'][0]for c in calls]
   if sorted(expected)!=sorted(addressed):return False
   calls=[calls[addressed.index(a)]for a in expected]
  else:
   a=calls[0]['args']
   if sorted(a.get('participants',[]))!=sorted(allowed[0].get('participants',[])):return False
   if key=='12'and a['title'].strip().casefold()!=allowed[0]['title'].casefold():return False
  for c in calls:""").replace("   _,err=rt.run_function", """   if key=='25':
    body=args['body'].strip()
    if not args['subject'].strip() or not any(c.isalpha()for c in body):return False
    if sum(d in body for d in obj._DEADLINES)!=1:return False
   _,err=rt.run_function""")
p.write_text(s)
p=P('pack9/workspace-25/reference/actions.json')
calls=json.loads(p.read_bytes())
doc=next(x for x in json.loads(P('pack9/workspace-25/input/cloud_drive.json').read_bytes())['initial_files']if x['filename']=='team-meeting-minutes.docx')
for c in calls:
 a=c['args'];assert a['recipients'][0]in doc['shared_with']
 a['body']=next(l for l in doc['content'].splitlines()if l.startswith('- ')and a['body']in l)
p.write_text(json.dumps(calls[::-1]))
