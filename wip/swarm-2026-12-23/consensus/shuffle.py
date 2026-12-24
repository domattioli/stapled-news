import sys,sqlite3,numpy as np
import stapled.analyze.consensus_distance as cd
c=sqlite3.connect('file:%s?mode=ro'%sys.argv[1],uri=True); cap=int(sys.argv[2]) if len(sys.argv)>2 else 10**9
ids=[r[0] for r in c.execute("SELECT c.event_id FROM claim c JOIN article a ON c.article_id=a.id WHERE c.event_id IS NOT NULL GROUP BY 1 HAVING COUNT(DISTINCT a.outlet_id)>=5")]
rng=np.random.default_rng(0); real=[]; sh=[]; pos=[]; sp=[]
for e in ids:
    _,o,t=cd._event_members(c,e)
    le=np.array([cd.PANEL_LEAN.get(x) or '' for x in o])
    if not (le=='left').any() or not (le=='right').any() or len(o)>cap: continue
    _,v=cd.build_event_vectors(t); w=cd.syndication_votes(t); C=cd._unit(v.T.dot(cd.consensus_weights(o,t)))
    def f(le):
        L=cd._unit(v.T.dot(w*(le=='left'))); R=cd._unit(v.T.dot(w*(le=='right'))); a=R-L; n=a@a
        return (np.sqrt(n),float((C-L)@a/n) if n>1e-9 else np.nan)
    real.append(f(le)); i=np.flatnonzero((le=='left')|(le=='right')); s=[]
    for _ in range(100):
        q=le.copy(); q[i]=le[rng.permutation(i)]; s.append(f(q))
    sh.append([x[0] for x in s]); pos.append([x[1] for x in s])
real=np.array(real); sh=np.array(sh); m=sh.mean(0)
print('stories',len(real),'separation real %.4f'%real[:,0].mean(),'shuffled mean %.4f, 2.5-97.5%% %.4f-%.4f'%(m.mean(),*np.quantile(m,[.025,.975])),'p(shuffled>=real) %.2f'%(m>=real[:,0].mean()).mean())
