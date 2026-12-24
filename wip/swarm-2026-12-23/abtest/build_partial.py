import csv, gzip, re, sys, time
from stapled.db import connect
from stapled.ingest.us_headlines import load_us_headlines
from stapled.align.cluster import align
S='/tmp/claude-0/s/719612208334/scratchpad'
out=S+'/e/cut_2026-08-13.csv'
with gzip.open(S+'/corpus/headlines-2026-11-18.csv.gz','rt',encoding='utf-8',newline='') as f, open(out,'w',newline='') as g:
    rd=csv.DictReader(f); w=csv.DictWriter(g,rd.fieldnames); w.writeheader(); n=0
    for r in rd:
        if re.sub(r'\D','',r['seendate'])[:8]<='20260813': w.writerow(r); n+=1
print('rows',n)
t=time.time(); conn=connect(S+'/e/partial.db')
print(load_us_headlines(conn,out),round(time.time()-t)); print(align(conn),round(time.time()-t))
