import sys; sys.path[:0]=['.','/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, numpy as np, warnings; warnings.filterwarnings('ignore')
from stapled.infer.model import RunConfig
from tests.unit.test_em_inference import _planted_events
from collections import Counter
d=sim.load(sim.S+'/dev/em_dev.py','e'); n=sim.load('src/stapled/infer/em.py','n')
for cert in (None,(.05,1)):
  for nm,m in (('dev',d),('new',n)):
    c=Counter(); its=[]; bad=[]
    for s in range(25):
        ev,_,_,_=_planted_events(s,certainty=cert)
        cbe={i:[dict(outlet_id=a,observation=b,certainty=cc,magnitude=None) for a,b,cc in cl] for i,cl in enumerate(ev)}
        ol=list(range(8)); r=m._run_em_single(cbe,ol,{i:i for i in ol},RunConfig(),42); c[r['status']]+=1; its.append(r['iterations'])
        if r['status']!='converged': bad.append(s)
    print(cert,nm,dict(c),'median iterations',np.median(its),bad)
