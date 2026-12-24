import sys; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/rev')
from common import *
rng=np.random.default_rng(0)
# (1) LL by brute force enumeration over ALL joint state vectors, one-iteration runs so that parameters are known
def brute(ev,sens,spec,pi,ix):
    E=list(ev); tot=0.0; post={e:0. for e in E}
    for st in itertools.product((0,1),repeat=len(E)):
        p=1.0
        for e,s in zip(E,st):
            p*=pi if s else 1-pi
            for c in ev[e]:
                a=(sens if s else spec)[ix[c['outlet_id']]]; q=c['certainty']*a+(1-c['certainty'])*.5
                p*=q if c['observation']==s else 1-q
        tot+=p
        for e,s in zip(E,st):
            if s: post[e]+=p
    return np.log(tot),{e:post[e]/tot for e in E}
worst=0; wp=0; n=0
for t in range(300):
    no,ne=rng.integers(2,5),rng.integers(1,8); full=t%2==0
    ev={e:[C(o,rng.random()<.6,1. if full else rng.uniform(0,1)) for o in rng.choice(no,rng.integers(1,no+1),replace=False)] for e in range(ne)}
    r=1+t%3; o,ix=idx(ev); g=np.random.default_rng(42+r); s0=g.uniform(.5,.95,len(o)); p0=g.uniform(.5,.95,len(o))
    x,_=fit(ev,new,r,max_iter=1); ll,po=brute(ev,s0,p0,.5,ix); worst=max(worst,abs(ll-x['log_likelihood']))
    flip=x['pi'] if False else None
    d1=max(abs(x['posteriors'][e][1]-po[e]) for e in ev); d2=max(abs(x['posteriors'][e][0]-po[e]) for e in ev); wp=max(wp,min(d1,d2)); n+=1
print('brute force: max |LL diff|',worst,'max |posterior diff| (up to swap)',wp,'n',n)
# monotone, cert 1 / cert<1 / extreme (clip active) / single-claim events
for name,lo,hi,cert in (('cert1 .55-.95',.55,.95,None),('cert1 .9-1 (clip)',.9,1.,None),('cert1 perfect outlets',1.,1.,None),('cert .05-1',.55,.95,(.05,1)),('cert .7 const',.55,.95,(.7,.7))):
    drops=[];nc=0;mi=[]
    for s in range(200):
        g=np.random.default_rng(s); no,ne=int(g.integers(3,10)),int(g.integers(3,60)); se,sp=g.uniform(lo,hi,no),g.uniform(lo,hi,no); ev={}
        for e in range(ne):
            z=g.random()<g.uniform(.2,.9); w=[o for o in range(no) if g.random()<.6]
            if w: ev[e]=[C(o,g.random()<(se[o] if z else 1-sp[o]),1. if cert is None else g.uniform(*cert)) for o in w]
        x,_=fit(ev,new,0); d=np.diff(x['ll_trace']); drops.append(min(0,d.min()) if len(d) else 0); nc+=x['status']!='converged'; mi.append(x['iterations'])
    print(f'{name:24s} runs with an LL drop >1e-9: {sum(v<-1e-9 for v in drops)}/200, worst drop {min(drops):.2e}, nonconverged {nc}, median iters {np.median(mi)}')
