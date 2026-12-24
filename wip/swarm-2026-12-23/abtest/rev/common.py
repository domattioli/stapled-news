import importlib.util, itertools, numpy as np
S='/tmp/claude-0/s/719612208334/scratchpad'
def load(p,n):
    s=importlib.util.spec_from_file_location(n,p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
new=load(S+'/e/review-a/src/stapled/infer/em.py','em_new'); old=load(S+'/base/src/stapled/infer/em.py','em_old')
from stapled.infer.model import RunConfig
def C(o,x,c=1.0): return {'outlet_id':int(o),'observation':int(x),'certainty':float(c),'magnitude':None}
def idx(ev):
    o=sorted({c['outlet_id'] for v in ev.values() for c in v}); return o,{x:i for i,x in enumerate(o)}
def fit(ev,mod=new,r=0,**k):
    o,ix=idx(ev); cfg=RunConfig(**k)
    if mod is new: return new._run_em_single(ev,o,ix,cfg,rng=np.random.default_rng(42+r) if r else None),o
    return old._run_em_single(ev,o,ix,cfg,seed=42+r),o
def best(ev,mod=new,**k):
    k.setdefault('restarts',5); b=None
    for r in range(k['restarts']):
        x,o=fit(ev,mod,r,**k)
        if b is None or x['log_likelihood']>b['log_likelihood']: b=x
    return b,o
