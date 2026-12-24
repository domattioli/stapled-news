import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, sqlite3, warnings; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
from scipy.stats import spearmanr, ttest_1samp
n=sim.load('src/stapled/infer/em.py','n'); pr=sim.load(sim.S+'/pr/em_pr.py','p')
c=sqlite3.connect(sim.S+'/db/al.db')
cbe=n._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); ix={o:i for i,o in enumerate(ol)}; J=len(ol)
nc=np.zeros(J)
for l in cbe.values():
    for x in l: nc[ix[x['outlet_id']]]+=1
class Jit:  # PR #39 restart: majority start plus N(0, .05), one value for sens and spec
    def __init__(s,k): s.r=np.random.default_rng(42+k)
def fit(cb,k,jitter=False):
    if not jitter: return n._run_em_single(cb,ol,ix,RunConfig(max_iter=1000),None if k==0 else np.random.default_rng(42+k))
    # emulate by monkeypatching uniform
    b0=start(cb); g=np.random.default_rng(42+k); v=np.clip(b0+g.normal(0,.05,J),.01,.99)
    class G:
        def uniform(self,a,b,n): return v
    return n._run_em_single(cb,ol,ix,RunConfig(max_iter=1000),G())
def start(cb):
    ag=np.zeros(J); t=np.zeros(J)
    for l in cb.values():
        m=int(sum(x['observation'] for x in l)>len(l)/2)
        for x in l: ag[ix[x['outlet_id']]]+=x['observation']==m; t[ix[x['outlet_id']]]+=1
    return np.clip(ag/np.maximum(t,1),.2,.95)
print('real corpus, PR-style jitter restarts:',[round(fit(cbe,k,True)['log_likelihood'],3) for k in range(1,5)])
for nm,(slo,shi,clo,chi,pi) in {'sens .9-.99 spec .5-.95 pi .93':(.9,.99,.5,.95,.93),'sens .93-.995 spec .1-.6 pi .93':(.93,.995,.1,.6,.93),'balanced .6-.95 pi .6':(.6,.95,.6,.95,.6)}.items():
    rows=[]; gain=[]
    for s in range(20):
        g=np.random.default_rng(s); se=g.uniform(slo,shi,J); sp=g.uniform(clo,chi,J); st={}; cb={}
        for e,l in cbe.items():
            st[e]=int(g.random()<pi); cb[e]=[{**x,'observation':int(g.random()<(se[ix[x['outlet_id']]] if st[e] else 1-sp[ix[x['outlet_id']]]))} for x in l]
        r=[fit(cb,k) for k in range(5)]; b=max(r,key=lambda x:x['log_likelihood']); gain.append(b['log_likelihood']-r[0]['log_likelihood'])
        big=nc>=50
        def sc(r): 
            rel=(r['sens']+r['spec'])/2; q=np.array([r['posteriors'][e][1]>.5 for e in cb]); t=np.array([st[e] for e in cb])
            return np.abs(np.r_[r['sens']-se,r['spec']-sp][np.r_[big,big]]).mean(), spearmanr(rel[big],((se+sp)/2)[big])[0], (q==t).mean(), (~q[t==0]).mean()
        rows.append((*sc(r[0]),*sc(b)))
    R=np.array(rows); d=R[:,4:]-R[:,:4]
    print(nm,'| LL gain median',round(np.median(gain),2),'max',round(max(gain),1)); 
    for i,m in enumerate(['MAE n>=50','rho n>=50','state acc','state-0 recall']): print(f"    {m:15s} majority {R[:,i].mean():.4f}  best-of-5 {R[:,i+4].mean():.4f}  p={ttest_1samp(d[:,i],0).pvalue:.2g}")
