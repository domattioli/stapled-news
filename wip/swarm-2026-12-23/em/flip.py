import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, sqlite3, warnings; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
n=sim.load('src/stapled/infer/em.py','n'); d=sim.load(sim.S+'/dev/em_dev.py','d')
c=sqlite3.connect(sim.S+'/db/al.db')
cbe=n._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); ix={o:i for i,o in enumerate(ol)}
for q in (0,1,2,5):
    r=n._run_em_single(cbe,ol,ix,RunConfig(max_iter=2000),None if q==0 else np.random.default_rng(42+q))
    print('real start',q,'unweighted mean reliability',((r['sens']+r['spec'])/2).mean())
# 3 good outlets on every event, 8 contrarian outlets on 10% of events
g=np.random.default_rng(0); cb={}; st={}
for e in range(200):
    s=int(g.random()<.6); st[e]=s
    cl=[dict(outlet_id=j,observation=s if g.random()<.95 else 1-s,certainty=1.0,magnitude=None) for j in range(3)]
    cl+=[dict(outlet_id=j,observation=1-s if g.random()<.9 else s,certainty=1.0,magnitude=None) for j in range(3,11) if g.random()<.1]
    cb[e]=cl
o=list(range(11))
for nm,m,a in (('dev',d,42),('new',n,None)):
    r=m._run_em_single(cb,o,{i:i for i in o},RunConfig(),a); print(nm,'state accuracy',np.mean([(r['posteriors'][e][1]>.5)==st[e] for e in cb]),'good outlets',np.round(((r['sens']+r['spec'])/2)[:3],2))
