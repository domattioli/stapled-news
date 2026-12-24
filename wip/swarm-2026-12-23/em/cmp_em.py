import sys,time; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/A')
import warnings; warnings.filterwarnings('ignore')
import sim, sqlite3, numpy as np; from stapled.infer.model import RunConfig
from emx import data
d=sim.load(sim.S+'/dev/em_dev.py','e'); n=sim.load('src/stapled/infer/em.py','n')
# identical parameter path for a fixed number of iterations
mx=0
for s in range(15):
    cbe,tr,se,sp=data(s); ol=list(range(len(se))); ix={i:i for i in ol}
    for k in (1,3,6):
        a=d._run_em_single(cbe,ol,ix,RunConfig(max_iter=k),42); b=n._run_em_single(cbe,ol,ix,RunConfig(max_iter=k),42)
        mx=max(mx,np.abs(a['sens']-b['sens']).max(),np.abs(a['spec']-b['spec']).max(),max(abs(a['posteriors'][e][1]-b['posteriors'][e][1]) for e in cbe))
print('max param/posterior difference at equal iteration count',mx)
c=sqlite3.connect(sim.S+'/db/al.db')
cbe=d._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); ix={o:i for i,o in enumerate(ol)}
for k in (1,6):
    a=d._run_em_single(cbe,ol,ix,RunConfig(max_iter=k),42); b=n._run_em_single(cbe,ol,ix,RunConfig(max_iter=k),42)
    print('real',k,np.abs(a['sens']-b['sens']).max(),np.abs(a['spec']-b['spec']).max(),max(abs(a['posteriors'][e][1]-b['posteriors'][e][1]) for e in cbe))
t=time.time(); b=n._run_em_single(cbe,ol,ix,RunConfig(),42); print('new real',time.time()-t,b['status'],b['iterations'],b['log_likelihood'],b['pi'])
import json,os

