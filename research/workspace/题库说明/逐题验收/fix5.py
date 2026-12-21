from guard import *
import sqlite3,zipfile,copy
def full(b):
 w=load_workbook(BytesIO(b),data_only=False)
 return {s.title:{(c.column,c.row):str(c.value)if c.data_type!='f'or isinstance(c.value,str)else str(getattr(c.value,'text',''))for c in s._cells.values()if c.value is not None}for s in w}
def check(a,b,c,pos):
 return list(set(c)^set(b))+guard(a,b,c,pos)
def trial(item):
 i,n,row,inp,gold=item;pos=row['answer_position']
 a,b=map(full,[inp,gold]);assert not check(a,b,b,pos)
 c=b.copy();c['extra']={};assert check(a,b,c,pos)
 altered=False
 for s in a.keys()&b.keys():
  for pt in a[s]:
   if a[s][pt]!=b[s].get(pt):continue
   c=b.copy();c[s]=b[s].copy();c[s][pt]='=99999999'
   if check(a,b,c,pos):altered=True;break
  if altered:break
 print(json.dumps(['SS:'+i,n,altered]),flush=True)
A=[r[4]for r in tab('精选逐题验收.csv')if r[6]=='保留需补判']
def spider():
 z=zipfile.ZipFile(path(P('mirror.txt').read_text()));D=json.loads(P('rows.json').read_bytes())
 for k in A:
  if not k.startswith('SP:'):continue
  q=D[k]['query'];db=D[k]['db_id'];c=sqlite3.connect(':memory:');c.deserialize(z.read('spider_data/database/'+db+'/'+db+'.sqlite'));c.execute('pragma trusted_schema=off')
  assert not c.execute(q).fetchall()
  script=dict(course_teach='update teacher set Hometown=(select Hometown from teacher where Teacher_ID=1) where Teacher_ID=2',
  flight_2='update airports set City=trim(City),AirportName=trim(AirportName),Country=trim(Country);update flights set SourceAirport=trim(SourceAirport),DestAirport=trim(DestAirport)',
  network_1='insert into likes(student_id,liked_id) select l.student_id,h.id from likes l cross join highschooler h where h.id not in (l.student_id,l.liked_id) limit 1',
  orchestra='update orchestra set conductor_id=(select conductor_id from conductor limit 1) where rowid in(select rowid from orchestra limit 2)',
  world_1='update countrylanguage set Language=lower(Language),IsOfficial=lower(IsOfficial)')[db]
  c.executescript(script)
  if k.endswith('/255')and not c.execute(q).fetchall():
   script2="update flights set DestAirport=(select AirportCode from airports where City='Aberdeen' limit 1) where rowid=(select rowid from flights limit 1)"
   c.execute(script2);script+=';'+script2
  ans=c.execute(q).fetchall()
  print(json.dumps([k,len(ans),script,ans]),flush=True);c.close()
if __name__=='__main__':
 spider()
 ver={r[0][3:]:r[6] for r in tab('../选题实证/表格912题复核.csv')}
 for p in v.SNAPSHOT.glob('*.tar.gz'):
  for a in v.cases(p):
   if 'SS:'+a[0] in A and a[2]['version']==ver[a[0]]:trial(a)
