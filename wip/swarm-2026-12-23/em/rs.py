import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, warnings; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
from tests.unit.test_em_inference import _planted_events
n=sim.load('src/stapled/infer/em.py','n'); pr=sim.load(sim.S+'/pr/em_pr.py','p')
def cb(ev): return {i:[dict(outlet_id=a,observation=b,certainty=cc,magnitude=None) for a,b,cc in cl] for i,cl in enumerate(ev)}
def score(r,st,se,sp): return np.abs(np.r_[r['sens']-se,r['spec']-sp]).mean(), np.mean([(r['posteriors'][i][1]>.5)==st[i] for i in range(len(st))])
for nm,k in {'default J8 N40':{}, 'weak .45-.75':dict(low=.45,high=.75),'liars .1-.95':dict(low=.1),'J5 N20':dict(n_outlets=5,n_events=20),'N200 weak':dict(n_events=200,low=.45,high=.75)}.items():
    b0=[];b1=[];better=0;seeds=[]
    for s in range(100):
        ev,st,se,sp=_planted_events(s,**k); c=cb(ev); J=len(se); ol=list(range(J)); ix={i:i for i in ol}
        r=[n._run_em_single(c,ol,ix,RunConfig(),None if q==0 else np.random.default_rng(42+q)) for q in range(5)]
        best=max(r,key=lambda x:x['log_likelihood']); b0.append(score(r[0],st,se,sp)); b1.append(score(best,st,se,sp))
        if best['log_likelihood']>r[0]['log_likelihood']+1e-2: better+=1; seeds.append((s,round(best['log_likelihood']-r[0]['log_likelihood'],2)))
    b0=np.array(b0);b1=np.array(b1); print(f"{nm:16s} better optimum {better}/100  MAE {b0[:,0].mean():.4f} -> {b1[:,0].mean():.4f}  acc {b0[:,1].mean():.4f} -> {b1[:,1].mean():.4f}",seeds[:8])
