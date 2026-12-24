import csv,gzip,sys,time,resource,html,re
csv.field_size_limit(10**9)
S='/tmp/claude-0/s/719612208334/scratchpad'; N=int(sys.argv[1])
rows=list(csv.DictReader(gzip.open(S+'/corpus/headlines-2026-11-18.csv.gz','rt')))[:N]
import numpy as np
from stapled.experiments.e7_consensus import _build_events_detail
A=[{"article_id":i,"outlet":r['domain'],"event_id":1,"title":r['title'],"distance":(hash(r['url'])%1000)/1000} for i,r in enumerate(rows)]
m0=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024; t=time.time()
d=_build_events_detail(A,[{"event_id":1,"consensus_headline":"x","n_outlets":5}])
print(sys.argv[2],N,'time %.1fs'%(time.time()-t),'peak RSS MB %.0f (before %.0f)'%(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,m0),len(d[0]['members']))
