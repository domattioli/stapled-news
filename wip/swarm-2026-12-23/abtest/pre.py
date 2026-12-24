import sys,sqlite3,time,collections
sys.path.insert(0,'scripts')
import ab_test_reliability_pyramid as ab
c=sqlite3.connect('/tmp/claude-0/s/719612208334/scratchpad/e/partial.db')
cl=ab.load_real_claims(c); P=ab.get_panel_outlets(c,['results/e4_external.csv','results/e4_external_fnn.csv'])
print('events',len(cl),'panel',len(P))
pr=[e for e,x in cl.items() if len(ab._outlets(x))>=3 and ab._outlets(x)&P]
new=ab.eligible_events(cl,P); print('eligible PR rule',len(pr),'corrected rule',len(new))
tr,_=ab.split_events(new,42); T={e:[x for x in new[e] if x['outlet_id'] not in P] for e in tr}
t=time.time(); r,d=ab.fit_reliability(T,5); print(d,round(time.time()-t,1),'s')
