import sys; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/rev')
from common import *
def sim(s,no,ne,lo,hi,pi,cov,cert):
    g=np.random.default_rng(s); se,sp=g.uniform(lo,hi,no),g.uniform(lo,hi,no); ev={};st={}
    for e in range(ne):
        z=int(g.random()<pi); w=[o for o in range(no) if g.random()<cov]
        if len(w)<2: continue
        ev[e]=[C(o,g.random()<(se[o] if z else 1-sp[o]),cert) for o in w]; st[e]=z
    return ev,st,se,sp
print('regime | restart1 vs best-of-5: state acc, sens/spec MAE | best is not restart 0 | swaps vs restart 0 (states mostly inverted) | statuses of best')
for name,a in {'8 outlets 40 ev c1':(8,40,.55,.95,.5,.7,1.),'8 outlets 40 ev c.7':(8,40,.55,.95,.5,.7,.7),'30 outlets 300 ev pi.9 c.7':(30,300,.55,.95,.9,.15,.7),'60 outlets 300 ev pi.95 spec low c.7':(60,300,.4,.98,.95,.08,.7),'3 outlets 15 ev c.7':(3,15,.55,.95,.5,.9,.7),'2 outlets 20 ev c.7':(2,20,.55,.95,.5,1.,.7)}.items():
    A1=[];A5=[];M1=[];M5=[];nb=0;inv=0;stt={};nf=0;rng_=[]
    for s in range(40):
        ev,st,se,sp=sim(s,*a)
        if len(ev)<3: continue
        runs=[fit(ev,new,r)[0] for r in range(5)]; o=idx(ev)[0]; b=max(range(5),key=lambda i:runs[i]['log_likelihood'])
        def ac(x): return np.mean([(x['posteriors'][e][1]>.5)==st[e] for e in ev])
        def ma(x): return np.mean(np.r_[abs(x['sens']-se[o]),abs(x['spec']-sp[o])])
        A1.append(ac(runs[0]));A5.append(ac(runs[b]));M1.append(ma(runs[0]));M5.append(ma(runs[b])); nb+=runs[b]['log_likelihood']>runs[0]['log_likelihood']+1e-6
        ag=np.mean([(runs[0]['posteriors'][e][1]>.5)==(runs[b]['posteriors'][e][1]>.5) for e in ev]); inv+=ag<.5
        stt[runs[b]['status']]=stt.get(runs[b]['status'],0)+1
        rng_.append(max(r['log_likelihood'] for r in runs)-min(r['log_likelihood'] for r in runs))
    d=np.array(M5)-np.array(M1); da=np.array(A5)-np.array(A1)
    print(f'{name:38s} acc {np.mean(A1):.3f}->{np.mean(A5):.3f} (paired {da.mean():+.3f} se {da.std(ddof=1)/len(da)**.5:.3f})  MAE {np.mean(M1):.3f}->{np.mean(M5):.3f} (paired {d.mean():+.4f} se {d.std(ddof=1)/len(d)**.5:.4f}) other {nb}/{len(A1)} inverted {inv} {stt}')
