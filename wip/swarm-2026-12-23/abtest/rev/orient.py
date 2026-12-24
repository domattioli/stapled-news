import sys; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/rev')
from common import *
# Same EM solution, three orientation rules: outlets (development), claims (A). Score against planted states.
def sim(seed,ne,groups,pi):
    g=np.random.default_rng(seed); acc=[];cov=[]
    for n,a,c in groups: acc+=[(a if isinstance(a,tuple) else (a,a))]*n; cov+=[c]*n
    ev={};st={}
    for e in range(ne):
        z=int(g.random()<pi); w=[o for o in range(len(acc)) if g.random()<cov[o]]
        if len(w)<2: continue
        ev[e]=[C(o,z if g.random()<acc[o][0 if z else 1] else 1-z) for o in w]; st[e]=z
    return ev,st
S_={
 'all good':(200,[(10,.85,.5)],.6),
 'rare contrarians (A test)':(200,[(3,.95,1.),(8,.1,.1)],.6),
 'few prolific contrarians, many rare good':(200,[(3,.1,1.),(12,.9,.1)],.6),
 'adversarial majority equal coverage 6v4':(200,[(6,.15,.5),(4,.9,.5)],.6),
 'adversarial minority 4v6':(200,[(4,.15,.5),(6,.9,.5)],.6),
 'prevalence .95, spec .5 (real-like)':(300,[(30,(.97,.5),.2)],.95),
 'prevalence .95, spec .2':(300,[(30,(.97,.2),.2)],.95),
 'prevalence .1':(300,[(12,.8,.4)],.1),
 'near chance':(200,[(10,.55,.5)],.6),
}
for name,(ne,gr,pi) in S_.items():
    a={'old':[], 'new':[]}; diff=0; mj=[]
    for s in range(40):
        ev,st=sim(s,ne,gr,pi); x,o=fit(ev,new,0); rel=(x['sens']+x['spec'])/2
        p={e:x['posteriors'][e][1]>.5 for e in ev}
        # undo A's orientation -> apply development's rule: flip if mean reliability <.5
        flip=rel.mean()<.5
        acc=np.mean([p[e]==st[e] for e in ev]); a['new'].append(acc); a['old'].append(1-acc if flip else acc); diff+=flip
        mj.append(np.mean([(np.mean([c['observation'] for c in ev[e]])>.5)==st[e] for e in ev]))
    print(f"{name:42s} rules differ {diff:2d}/40  state accuracy: old rule {np.mean(a['old']):.3f} (min {min(a['old']):.2f})  A {np.mean(a['new']):.3f} (min {min(a['new']):.2f})  majority vote {np.mean(mj):.3f}")
