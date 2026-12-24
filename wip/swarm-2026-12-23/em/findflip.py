import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np
from stapled.infer.model import RunConfig
from tests.unit.test_em_inference import _planted_events
n=sim.load(sim.S+'/em_fl.py','n'); n.FL=[]
def cb(ev): return {i:[dict(outlet_id=a,observation=b,certainty=cc,magnitude=None) for a,b,cc in cl] for i,cl in enumerate(ev)}
for nm,k in {'def':{},'J3 N10 .1':dict(n_outlets=3,n_events=10,low=.1),'J3 N20':dict(n_outlets=3,n_events=20,low=.1),'J5 .1':dict(n_outlets=5,low=.1),'J8 .1':dict(low=.1)}.items():
    hit=[]
    for s in range(300):
        ev,st,se,sp=_planted_events(s,**k); c=cb(ev); J=len(se); ol=sorted({x[0] for l in ev for x in l}); n.FL.clear()
        r=n._run_em_single(c,ol,{o:i for i,o in enumerate(ol)},RunConfig())
        if n.FL: hit.append((s,r['status'],r['iterations']))
    print(nm,len(hit),hit[:8])
