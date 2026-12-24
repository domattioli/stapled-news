import sys,time; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/rev'); sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/review-a/tests/unit')
from common import *
import test_online_em_recovery as T
M={'dev':load(S+'/base/src/stapled/infer/online_em.py','o_old').OnlineEM,'pr39':load(S+'/e/rev/pr39/online_em.py','o_39').OnlineEM,'A':load(S+'/e/review-a/src/stapled/infer/online_em.py','o_new').OnlineEM}
def run(cls,conn,oid,eid,bs):
    for t in ('em_suffstats','em_state','reliability_snapshot'): conn.execute(f'DELETE FROM {t}')
    em=cls(list(oid),conn=conn); p=[]
    for s in range(0,len(eid),bs):
        b=eid[s:s+bs]; r=em.e_step_batch(b)
        try: em.accumulate(r['batch_stats'],s//bs,posteriors=r['posteriors'])
        except TypeError: em.accumulate(r['batch_stats'],s//bs)
        p+=[r['posteriors'][e][1] for e in b]
    return em,np.array(p)
def reg(name,mk,n=400,pi=.6,cov=.5,bss=(1,8,32),shuffle=False,sort=False):
    for bs in bss:
        out={k:[] for k in M}
        for s in range(12):
            g=np.random.default_rng(500+s); se,sp=mk(g); conn,oid,eid,st=T._planted_stream(s,se,sp,n_events=n,pi=pi,coverage=cov)
            if sort: o=np.argsort(st,kind='stable'); eid=[eid[i] for i in o]; st=st[o]
            for k,cls in M.items():
                em,p=run(cls,conn,oid,eid,bs); q=em.params()
                mae=np.mean([abs(q[o]['sens']-a)+abs(q[o]['spec']-b) for o,a,b in zip(oid,se,sp)])/2
                h=len(p)//2; f=min(40,len(p)); rel=np.array([q[o]['reliability'] for o in oid]); tr=(se+sp)/2
                rho=np.corrcoef(rel,tr)[0,1] if tr.std()>1e-9 and rel.std()>1e-9 else np.nan
                out[k].append((mae,np.mean((p[h:]>.5)==st[h:]),np.mean((p[:f]>.5)==st[:f]),abs(em.pi-pi),rho))
            conn.close()
        for k,v in out.items(): v=np.array(v); print(f'{name:32s} bs={bs:2d} {k:5s} MAE {v[:,0].mean():.3f} (max {v[:,0].max():.3f}) late acc {v[:,1].mean():.3f} (min {v[:,1].min():.2f}) first-40 acc {v[:,2].mean():.3f} |pi err| {v[:,3].mean():.3f} corr {np.nanmean(v[:,4]):.2f}')
u=lambda lo,hi,n=10:(lambda g:(g.uniform(lo,hi,n),g.uniform(lo,hi,n)))
reg('mixed .55-.95',u(.55,.95))
reg('pi .95',u(.55,.95),pi=.95)
reg('low spec .3-.6 pi .9',lambda g:(g.uniform(.85,.99,10),g.uniform(.3,.6,10)),pi=.9)
reg('perfect outlets',lambda g:(np.ones(10),np.ones(10)),bss=(1,8))
reg('sorted: all state 0 first',u(.55,.95),sort=True,bss=(1,8))
reg('40 sparse outlets cov .08',u(.55,.95,40),cov=.08)
