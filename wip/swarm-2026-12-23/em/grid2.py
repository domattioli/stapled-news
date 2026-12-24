import sys; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/A')
import sim, numpy as np, types
dev=sim.load(sim.S+'/dev/online_em_dev.py','d')
def variant(k,pik,clip=0.01):
    class V(dev.OnlineEM):
        def accumulate(self,bs,t,posteriors=None):
            g=(t+2.)**-.6
            super().accumulate(bs,t)
            for o in self.outlet_ids:
                a=k*g; tp,fp,tn,fn=self.exp_tp[o],self.exp_fp[o],self.exp_tn[o],self.exp_fn[o]
                if tp+fn+a>0: self.sens[o]=float(np.clip((tp+.7*a)/(tp+fn+a),clip,1-clip))
                if tn+fp+a>0: self.spec[o]=float(np.clip((tn+.7*a)/(tn+fp+a),clip,1-clip))
            if pik is not None and posteriors:
                n=len(posteriors); st=g*n/(n+pik*g)
                self.pi=float(np.clip((1-st)*self.pi+st*np.mean([p[1] for p in posteriors.values()]),.01,.99))
    return types.SimpleNamespace(OnlineEM=V)
mods={'dev':(dev,False),'pr39':(sim.load(sim.S+'/pr/online_em_pr.py','p'),True)}
for k in (2,5,10): mods[f'k{k},pi0']=(variant(k,0),True); mods[f'k{k},pi{k}']=(variant(k,k),True)

scen={'base':dict(),'weak':dict(lo=.5,hi=.75),'pi.85':dict(pi=.85),'pi.95 B1':dict(pi=.95,B=1),'sparse J30':dict(J=30,cov=.1),'B1 N400':dict(B=1),'B1 weak':dict(B=1,lo=.5,hi=.75),'B1 pi.85':dict(B=1,pi=.85),'sparse B1':dict(J=30,cov=.1,B=1)}
for n,k in scen.items():
    k=dict(k); B=k.pop('B',8); res={m:[] for m in mods}
    for s in range(12):
        conn,oid,ev,truth,sens,spec=sim.make(100+s,**k)
        for m,(mod,up) in mods.items():
            em,post=sim.run(mod,conn,oid,ev,B,up); res[m].append(sim.evalu(em,post,oid,ev,truth,sens,spec))
        conn.close()
    print(n)
    for m,r in res.items():
        r=np.array(r); print(f"   {m:9s} MAE {r[:,0].mean():.3f} max {r[:,0].max():.3f} rho {np.nanmean(r[:,1]):+.3f} min {np.nanmin(r[:,1]):+.2f} acc {r[:,2].mean():.3f} min {r[:,2].min():.2f} pi {r[:,3].mean():.2f}")
