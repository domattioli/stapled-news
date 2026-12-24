"""Synthetic Dawid-Skene stream with planted sens/spec; compares OnlineEM implementations."""
import sys, argparse, importlib.util, sqlite3
import numpy as np
from scipy.stats import spearmanr
from stapled.db import connect
S='/tmp/claude-0/s/719612208334/scratchpad/A'
def load(p,name):
    sp=importlib.util.spec_from_file_location(name,p); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
def make(seed,J=10,N=400,pi=0.6,cov=0.5,lo=.55,hi=.95,cert=None):
    rng=np.random.default_rng(seed)
    sens=rng.uniform(lo,hi,J); spec=rng.uniform(lo,hi,J)
    conn=connect(':memory:')
    oid=[conn.execute("INSERT INTO outlet (name,is_synthetic) VALUES (?,1)",(f"o{j}",)).lastrowid for j in range(J)]
    truth={}
    ev=[]
    for e in range(N):
        s=int(rng.random()<pi)
        eid=conn.execute("INSERT INTO event (label,true_state) VALUES (?,?)",(f"e{e}",s)).lastrowid
        truth[eid]=s; ev.append(eid)
        for j in range(J):
            if rng.random()>cov: continue
            p=sens[j] if s else 1-spec[j]
            obs=int(rng.random()<p)
            aid=conn.execute("INSERT INTO article (outlet_id,url) VALUES (?,?)",(oid[j],f"u{e}-{j}")).lastrowid
            c=1.0 if cert is None else float(rng.uniform(*cert))
            conn.execute("INSERT INTO claim (article_id,event_id,action,certainty) VALUES (?,?,?,?)",(aid,eid,'occurred' if obs else 'did-not-occur',c))
    conn.commit()
    return conn,oid,ev,truth,sens,spec
def run(mod,conn,oid,ev,B,use_post=True):
    for t in ("em_suffstats","reliability_snapshot","em_state"): conn.execute(f"DELETE FROM {t}")
    em=mod.OnlineEM(list(oid),conn=conn)
    post={}
    for i in range(0,len(ev),B):
        r=em.e_step_batch(ev[i:i+B]); post.update(r["posteriors"])
        if use_post: em.accumulate(r["batch_stats"],i//B,posteriors=r["posteriors"])
        else: em.accumulate(r["batch_stats"],i//B)
    return em,post
def evalu(em,post,oid,ev,truth,sens,spec):
    p=em.params(); es=np.array([p[o]["sens"] for o in oid]); ep=np.array([p[o]["spec"] for o in oid])
    mae=np.mean(np.abs(np.r_[es-sens,ep-spec])); rho=spearmanr((es+ep)/2,(sens+spec)/2)[0]
    half=ev[len(ev)//2:]
    acc=np.mean([(post[e][1]>.5)==truth[e] for e in half if e in post])
    return mae,rho,acc,float(em.pi)
if __name__=="__main__":
    a=argparse.ArgumentParser(); a.add_argument('--mine'); a.add_argument('--seeds',type=int,default=12); A=a.parse_args()
    mods={'dev':(load(S+'/dev/online_em_dev.py','d'),False),'pr39':(load(S+'/pr/online_em_pr.py','p'),True)}
    if A.mine: mods['mine']=(load(A.mine,'m'),True)
    scen={'base N400 B8 pi.6':dict(),'short N80 B8':dict(N=80),'weak .5-.75':dict(lo=.5,hi=.75),'pi.85':dict(pi=.85),'cert.5-1':dict(cert=(.5,1)),'sparse J30 cov.1':dict(J=30,cov=.1),'N2000 B8':dict(N=2000),'B1 N400':dict(B=1),'B400 one batch':dict(B=400),'liars .1-.95':dict(lo=.1,hi=.95)}
    for n,k in scen.items():
        k=dict(k); B=k.pop('B',8); res={m:[] for m in mods}
        for s in range(A.seeds):
            d=make(s,**k); conn,oid,ev,truth,sens,spec=d
            for m,(mod,up) in mods.items():
                em,post=run(mod,conn,oid,ev,B,up); res[m].append(evalu(em,post,oid,ev,truth,sens,spec))
            conn.close()
        print(n); 
        for m,r in res.items():
            r=np.array(r); print(f"   {m:6s} MAE {r[:,0].mean():.3f} (sd {r[:,0].std():.3f}, max {r[:,0].max():.3f}) rho {np.nanmean(r[:,1]):+.3f} min {np.nanmin(r[:,1]):+.2f} acc {r[:,2].mean():.3f} min {r[:,2].min():.2f} pi {r[:,3].mean():.2f}")
