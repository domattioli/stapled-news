import json,sys,numpy as np, sqlite3, collections
sys.path.insert(0,'scripts')
import bootstrap_contested_mae as b, ab_test_reliability_pyramid as ab
rows=json.load(open('results_us/ab_test_reliability_pyramid.json'))['per_event']; C=b.contested(rows); d=b.improvements(C)
print('skew',float(((d-d.mean())**3).mean()/d.std()**3),'sd',d.std(ddof=1))
o=np.argsort(-abs(d)); print([(C[i]['event_id'],C[i]['n_non_anchor'],C[i]['n_anchor'],C[i]['anchor_label'],round(d[i],4)) for i in o[:6]])
print('contested n_non_anchor',sorted(r['n_non_anchor'] for r in C)); print('contested, one panel article',sum(r['n_anchor']==1 for r in C))
print('contested MAE naive/rel',np.mean([abs(r['naive_score']-r['anchor_label']) for r in C]),np.mean([abs(r['reliability_score']-r['anchor_label']) for r in C]))
for s in (0,1,2,7): print('seed',s,b.percentile_interval(d,seed=s))
from scipy import stats; print('t', stats.ttest_1samp(d,0), stats.wilcoxon(d))
# min detectable: n needed for 80% power at this effect size
z=1.96+0.8416; print('n for 80% power at observed effect',(z*d.std(ddof=1)/d.mean())**2)
# coverage of percentile interval when the observed d is the population, n=25
rng=np.random.default_rng(0); h=0
for i in range(2000):
    x=rng.choice(d,25); lo,hi=b.percentile_interval(x,1000,seed=i); h+=lo<=d.mean()<=hi
print('plug-in coverage n=25',h/2000)
# split leakage / shared copy on rebuilt data (no scores)
c=sqlite3.connect(S+'/e/partial.db' if (S:='/tmp/claude-0/s/719612208334/scratchpad') else '')
P=ab.get_panel_outlets(c,['results/e4_external.csv','results/e4_external_fnn.csv'])
cl=ab.load_real_claims(c); el=ab.eligible_events(cl,P)
import re
q=c.execute("select c.event_id,a.outlet_id,a.title,o.name from claim c join article a on a.id=c.article_id join outlet o on o.id=a.outlet_id where c.event_id is not null").fetchall()
ev=collections.defaultdict(list)
for e,oid,t,n in q:
    if e in el: ev[e].append((oid,re.sub(r'\W+',' ',t.lower()).strip()))
same=sum(bool({t for o,t in v if o in P}&{t for o,t in v if o not in P}) for v in ev.values())
rep=sum(len(v)>len({o for o,_ in v}) for v in ev.values())
print('eligible',len(ev),'events with an identical headline on panel and non-panel side',same,'events where an outlet votes more than once',rep)
tie=sum(np.mean([x['observation'] for x in v if x['outlet_id'] in P])==.5 for v in el.values()); print('panel ties',tie)
names=dict(c.execute('select id,name from outlet')); print('panel outlets',sorted(names[p] for p in P))
neg=collections.Counter(); 
for a,n in c.execute("select action,count(*) from claim group by 1"): print(a,n)
