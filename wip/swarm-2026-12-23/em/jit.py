import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, warnings; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
from tests.unit.test_em_inference import _planted_events
n=sim.load('src/stapled/infer/em.py','n')
def cb(ev): return {i:[dict(outlet_id=a,observation=b,certainty=cc,magnitude=None) for a,b,cc in cl] for i,cl in enumerate(ev)}
for nm,k in {'J8 N40':{}, 'weak':dict(low=.45,high=.75)}.items():
    u=j=0
    for s in range(100):
        ev,*_=_planted_events(s,**k); c=cb(ev); ol=list(range(8)); ix={i:i for i in ol}; R=RunConfig()
        a=np.zeros(8);t=np.zeros(8)
        for l in c.values():
            m=int(sum(x['observation'] for x in l)>len(l)/2)
            for x in l: a[x['outlet_id']]+=x['observation']==m; t[x['outlet_id']]+=1
        a=np.clip(a/t,.2,.95); b0=n._run_em_single(c,ol,ix,R)['log_likelihood']
        def J(q):
            v=np.clip(a+np.random.default_rng(42+q).normal(0,.05,8),.01,.99)
            class G: uniform=lambda self,*_: v
            return G()
        u+=max(n._run_em_single(c,ol,ix,R,np.random.default_rng(42+q))['log_likelihood'] for q in range(1,5))>b0+.01
        j+=max(n._run_em_single(c,ol,ix,R,J(q))['log_likelihood'] for q in range(1,5))>b0+.01
    print(nm,'better optimum found: uniform start',u,'PR jitter',j,'of 100')
