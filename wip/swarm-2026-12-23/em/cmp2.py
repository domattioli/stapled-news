import sys,pickle; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/A')
import sim, sqlite3, numpy as np; from stapled.infer.model import RunConfig
n=sim.load(sim.S+'/em_head.py','n'); c=sqlite3.connect(sim.S+'/db/al.db'); a=pickle.load(open(sim.S+'/devreal.pkl','rb'))
cbe=n._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); ix={o:i for i,o in enumerate(ol)}
for mi in (200,):
    b=n._run_em_single(cbe,ol,ix,RunConfig(max_iter=mi),42)
    print(a['status'],a['iterations'],b['status'],b['iterations'],'sens',np.abs(a['sens']-b['sens']).max(),'spec',np.abs(a['spec']-b['spec']).max(),'n spec>1e-3',(np.abs(a['spec']-b['spec'])>1e-3).sum(),'states',sum((a['posteriors'][e][1]>.5)!=(b['posteriors'][e][1]>.5) for e in cbe),'post',max(abs(a['posteriors'][e][1]-b['posteriors'][e][1]) for e in cbe))
