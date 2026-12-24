import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import numpy as np, sim
from scipy.stats import spearmanr
from tests.unit.test_online_em_recovery import _planted_stream
def go(mod,B=1,post=True,n=12,off=1000,N=400):
    rh=[];ac=[]
    for seed in range(n):
        rng=np.random.default_rng(off+seed); sens,spec=rng.uniform(.55,.95,10),rng.uniform(.55,.95,10)
        conn,oid,ev,st=_planted_stream(seed,sens,spec,n_events=N); em=mod.OnlineEM(oid,conn=conn); p=[]
        for i in range(0,N,B):
            r=em.e_step_batch(ev[i:i+B])
            em.accumulate(r['batch_stats'],i//B,**({'posteriors':r['posteriors']} if post else {})); p+=[r['posteriors'][e][1] for e in ev[i:i+B]]
        q=em.params(); rh.append(spearmanr((sens+spec)/2,[q[o]['reliability'] for o in oid])[0]); ac.append(np.mean((np.array(p)[N//2:]>.5)==st[N//2:])); conn.close()
    return f"rho mean {np.mean(rh):.2f} min {min(rh):.2f}  acc mean {np.mean(ac):.2f} min {min(ac):.2f}"
if __name__=='__main__':
    S=sim.S
    d=sim.load(S+'/dev/online_em_dev.py','d'); p=sim.load(S+'/pr/online_em_pr.py','p'); m=sim.load('src/stapled/infer/online_em.py','m')
    for B in (1,8):
        print(B,'dev ',go(d,B,False)); print(B,'pr  ',go(p,B)); print(B,'pr-nopost',go(p,B,False)); print(B,'mine',go(m,B,False))
