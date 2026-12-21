from python6 import *
before=need.copy()
packages('poppler-utils poppler-data')
for n in need-before:dl(n)
s=P('second6.py').read_text().replace("packages('py3-cryptography')","packages('py3-cryptography poppler-utils poppler-data')").replace(",'SB:radar-vital-signs','SB:tictoc-unnecessary-abort-detection'","").replace(r':\\n    if np.array_equal',r':\n    if np.array_equal').replace("'second6',2400","'third6',1800")
P('third6.py').write_text(s)
