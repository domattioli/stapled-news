from emx import *
import warnings; warnings.filterwarnings('ignore')
def mv_init(F,J):
    ev,o,x,c,N=F; frac=np.bincount(ev,x,N)/np.bincount(ev,minlength=N); maj=(frac>.5).astype(int)
    a=np.bincount(o,x==maj[ev],J)/np.maximum(np.bincount(o,minlength=J),1); return np.clip(a,.2,.95)
def pseudo(F,r):
    ev,o,x,c,N=F; p1=r['sens'][o]*c+(1-c)*.5; p0=r['spec'][o]*c+(1-c)*.5
    l1=np.where(x==1,p1,1-p1); l0=np.where(x==0,p0,1-p0); q=r['q'][ev]
    return np.log((1-q)*l0+q*l1+1e-10).sum()
scen={'synth-like J5 N20':dict(J=5,N=20,cov=1,lo=.6),'J8 N40':dict(),'J8 N40 weak':dict(lo=.45,hi=.75),'J8 N40 liars':dict(lo=.1),'J10 N200':dict(J=10,N=200),'J30 N200 sparse':dict(J=30,N=200,cov=.12),'J8 N200 weak':dict(N=200,lo=.45,hi=.75)}
def sc(r,tr,se,sp):
    t=np.array(list(tr.values())); return (np.abs(np.r_[r['sens']-se,r['spec']-sp]).mean(), np.mean((r['q']>.5)==t))
for n,k in scen.items():
    acc={}; diff={}; misrank=0; tot=0
    for s in range(40):
        cbe,tr,se,sp=data(s,**k); J=len(se); F=flat(cbe,J); a=mv_init(F,J); rng=np.random.default_rng(7000+s)
        base=fit(F,J,a.copy(),a.copy())
        cand={'pr .05':[np.clip(a+rng.normal(0,.05,J),.01,.99) for _ in range(4)],'U(.5,.95)':[rng.uniform(.5,.95,J) for _ in range(4)],'U(.05,.95)':[rng.uniform(.05,.95,J) for _ in range(4)]}
        acc.setdefault('mv only',[]).append(sc(base,tr,se,sp))
        for m,ins in cand.items():
            rs=[base]+[fit(F,J,i.copy(),i.copy()) for i in ins]; b=max(rs,key=lambda r:r['ll'])
            acc.setdefault(m,[]).append(sc(b,tr,se,sp)); diff[m]=diff.get(m,0)+(b['ll']>base['ll']+1e-3)
            if m=='U(.5,.95)':
                b2=max(rs,key=lambda r:pseudo(F,r)); tot+=1; misrank+=b2['ll']<b['ll']-1e-3
                acc.setdefault('U(.5,.95) old-LL pick',[]).append(sc(b2,tr,se,sp))
    print(n,'| misranked by old LL',misrank,'/',tot)
    for m,v in acc.items():
        v=np.array(v); print(f"   {m:22s} MAE {v[:,0].mean():.3f} acc {v[:,1].mean():.3f} min {v[:,1].min():.2f} better-LL-than-mv {diff.get(m,'-')}/40")
