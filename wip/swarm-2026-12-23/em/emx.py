"""Fast numpy DS EM for experiments: marginal LL, configurable M-step/initialisation."""
import sys; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/A')
import numpy as np, sim
em_dev=sim.load(sim.S+'/dev/em_dev.py','emdev')
from stapled.infer.model import RunConfig
def data(seed,J=8,N=40,pi=.5,cov=.7,lo=.55,hi=.95,cert=(.5,1)):
    rng=np.random.default_rng(seed); sens=rng.uniform(lo,hi,J); spec=rng.uniform(lo,hi,J)
    cbe={}; truth={}
    for e in range(N):
        s=int(rng.random()<pi); c=[]
        for j in range(J):
            if rng.random()<cov:
                p=sens[j] if s else 1-spec[j]
                c.append(dict(outlet_id=j,observation=int(rng.random()<p),certainty=float(rng.uniform(*cert)) if cert else 1.0,magnitude=None))
        if c: cbe[e]=c; truth[e]=s
    return cbe,truth,sens,spec
def flat(cbe,J):
    ev=[];o=[];x=[];c=[]
    for i,(e,cl) in enumerate(cbe.items()):
        for k in cl: ev.append(i);o.append(k['outlet_id']);x.append(k['observation']);c.append(k['certainty'])
    return np.array(ev),np.array(o),np.array(x),np.array(c),len(cbe)
def fit(F,J,sens,spec,max_iter=200,tol=1e-6,exact=False,pi=.5):
    ev,o,x,c,N=F; tr=[]; ptr=[]
    for it in range(max_iter):
        p1=np.clip(sens[o]*c+(1-c)*.5,1e-9,1-1e-9); p0=np.clip(spec[o]*c+(1-c)*.5,1e-9,1-1e-9)
        l1=np.where(x==1,p1,1-p1); l0=np.where(x==0,p0,1-p0)
        a1=np.log(pi)+np.bincount(ev,np.log(l1),N); a0=np.log1p(-pi)+np.bincount(ev,np.log(l0),N)
        m=np.logaddexp(a0,a1); q=np.exp(a1-m); ll=m.sum(); tr.append(ll)
        if exact:
            r1=c*np.where(x==1,sens[o],1-sens[o])/l1; r0=c*np.where(x==0,spec[o],1-spec[o])/l0
        else: r1=r0=c
        w1=q[ev]*r1; w0=(1-q[ev])*r0
        d1=np.bincount(o,w1,J); d0=np.bincount(o,w0,J)
        sens=np.clip(np.where(d1>0,np.bincount(o,w1*x,J)/np.maximum(d1,1e-300),.5),.01,.99)
        spec=np.clip(np.where(d0>0,np.bincount(o,w0*(1-x),J)/np.maximum(d0,1e-300),.5),.01,.99)
        pi=float(np.clip(q.mean(),1e-12,1-1e-12))
        if it>=5 and abs(tr[-1]-tr[-2])<tol: break
    if np.mean((sens+spec)/2)<.5: sens,spec=1-spec,1-sens; q=1-q; pi=1-pi
    return dict(sens=sens,spec=spec,q=q,ll=tr[-1],tr=np.array(tr),it=it+1,pi=pi)
