from pathlib import Path as P
s=P('lean5.py').read_text(encoding='utf-8-sig')
s=s.replace(" print(i,", """ if i=='aime_1984_p1':s+='\\nlemma sum_pairs'+path(r[15]).read_text().split('lemma sum_pairs')[1].split('theorem aime_1984_p1')[0]
 print(i,""").replace("+'\\n#print axioms '+i+'\\n'","+'\\n#check '+i+'\\n'").replace("selected.lean","selectedB.lean").replace("'leanrun',1300,2250","'leanB',1600,3600")
P('leanB.py').write_text(s)
