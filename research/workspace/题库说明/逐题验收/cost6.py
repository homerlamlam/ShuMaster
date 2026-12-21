from sk4 import *
import ast,types,math
sys.path[:0]=['pkg','deps4','vision4']
import pandas as pd
for name,h in [('utils/func','7f3f0ff0558fae1a2d1ad714d9d6503048ca1d4bc1c9e1dcada18f73b02dbf3c'),('evaluation/hard_constraint','18ffc300e9b61b87bcaf27fd54c5aa09c1319a4f403f308b53df3b696e5185b5')]:
 b=path(root('TP')+name+'.py').read_bytes();assert hashlib.sha256(b).hexdigest()==h
 t=ast.parse(b);t.body=[n for n in t.body if getattr(n,'name','')in ('get_valid_name_city','extract_before_parenthesis','extract_from_to','get_total_cost')]
 exec(compile(t,'cost','exec'),globals())
D=json.loads(P('rows.json').read_bytes())
def indexed(kind,db,fields):
 names=set()
 for row in db.data.to_dict('records'):
  a,b=row.get(fields[0]),row.get(fields[1])
  if not isinstance(a,str) or not isinstance(b,str):continue
  if kind=='transportation':
   names.add('Flight Number: '+a+', from '+b+' to '+str(row['DestCityName']))
  else:names.add(a+', '+b)
 return names
def checked_cost(q,unit,kind,names):
 # Explicitly limited to one populated field. Never interpret lookup failure as a free item.
 if unit[kind] not in names or any(v!='-'for k,v in unit.items()if k!=kind):
  return None
 return float(get_total_cost(q,[unit]))
def trial(k):
 global restaurants,accommodation,flight
 d=D[k];split,num=k[3:].split('/')
 data=json.loads(next(l for j,l in enumerate(path(root('TP')+'database/'+split+'_ref_info.jsonl').open('rb'),1)if j==int(num)))
 def table(prefix):return types.SimpleNamespace(data=pd.DataFrame([x for name,v in data.items()if name.startswith(prefix)and isinstance(v,list) for x in v if isinstance(x,dict)]))
 restaurants=table('Restaurants in');accommodation=table('Accommodations in');flight=table('Flight from')
 q=dict(days=int(d['days']),people_number=int(d['people_number']));n=q['people_number']
 probes=[]
 for kind,db,fields in [('breakfast',restaurants,('Name','City','Average Cost')),('accommodation',accommodation,('NAME','city','price')),('transportation',flight,('Flight Number','OriginCityName','Price'))]:
  for item in db.data.to_dict('records'):
   if fields[0]not in item or not isinstance(item[fields[0]],str):continue
   if kind=='transportation':
    entry='Flight Number: '+item[fields[0]]+', from '+str(item[fields[1]])+' to '+str(item['DestCityName'])
   else:entry=item[fields[0]]+', '+item[fields[1]]
   unit=dict(breakfast='-',lunch='-',dinner='-',transportation='-',accommodation='-',current_city='-')
   unit[kind]=entry
   expected=float(item[fields[2]])*(math.ceil(n/float(item['maximum occupancy']))if kind=='accommodation'else n)
   names=indexed(kind,db,fields)
   got=checked_cost(q,unit,kind,names)
   assert got==expected
   unit[kind]=entry.replace(item[fields[0]],'__missing_record__')
   invalid=float(get_total_cost(q,[unit]))
   assert checked_cost(q,unit,kind,names) is None
   probes.append([kind,expected,got,invalid,"rejected"]);break
 return probes
for r in tab('1180题运行记录.csv'):
 k=r[4]
 if not k.startswith('TP:'):continue
 try:print(json.dumps([k,trial(k)]),flush=True)
 except Exception as e:print(json.dumps([k,'err',str(e)[:90]]),flush=True)
