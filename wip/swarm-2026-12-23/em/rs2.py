import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, warnings, sqlite3; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
from scipy.stats import ttest_1samp, spearmanr
from tests.unit.test_em_inference import _planted_events
from rs import cb, score
n=sim.load('src/stapled/infer/em.py','n')
class J:  # PR #39 start: majority agreement + N(0, .05), same value for sens and spec
    pass
print('--- paired MAE change of max-likelihood pick, PR jitter vs uniform start, 300 seeds')
for nm,k in {'J8 N40':{}, 'weak':dict(low=.45,high=.75),'J5 N20 synth-like':dict(n_outlets=5,n_events=20),'J8 N200':dict(n_events=200)}.items():
    du=[]; 
    for s in range(300):
        ev,st,se,sp=_planted_events(1000+s,**k); c=cb(ev); Jn=len(se); ol=list(range(Jn)); ix={i:i for i in ol}
        r=[n._run_em_single(c,ol,ix,RunConfig(),None if q==0 else np.random.default_rng(42+q)) for q in range(5)]
        b=max(r,key=lambda x:x['log_likelihood']); a0=score(r[0],st,se,sp); a1=score(b,st,se,sp); du.append((a1[0]-a0[0],a1[1]-a0[1]))
    du=np.array(du); t=ttest_1samp(du[:,0],0); print(f"{nm:18s} dMAE {du[:,0].mean():+.4f} (p={t.pvalue:.1e})  dAcc {du[:,1].mean():+.4f} (p={ttest_1samp(du[:,1],0).pvalue:.1e})")
c=sqlite3.connect(sim.S+'/db/al.db')
cbe=n._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); ix={o:i for i,o in enumerate(ol)}
print('--- real corpus'); base=None
nc=np.zeros(len(ol)); 
for l in cbe.values():
    for x in l: nc[ix[x['outlet_id']]]+=1
for q in range(12):
    r=n._run_em_single(cbe,ol,ix,RunConfig(max_iter=2000),None if q==0 else np.random.default_rng(42+q)); st=np.array([r['posteriors'][e][1]>.5 for e in cbe]); rel=(r['sens']+r['spec'])/2
    if base is None: base=(st,rel)
    big=nc>=50
    print(q,r['status'],r['iterations'],round(r['log_likelihood'],3),'pi',round(r['pi'],3),'state0 events',int((~st).sum()),'state changes',int((st!=base[0]).sum()),'rel max diff',round(abs(rel-base[1]).max(),3),'rho(rel) n>=50',round(spearmanr(rel[big],base[1][big])[0],3))
