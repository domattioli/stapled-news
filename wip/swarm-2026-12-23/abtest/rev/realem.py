import sys,sqlite3,time; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/e/rev')
from common import *
import shutil
c=sqlite3.connect('file:'+S+'/db/base_aligned.db?mode=ro',uri=True) if False else sqlite3.connect(S+'/e/partial.db')
def L(m): 
    x=m._load_claims_by_event(c,None,is_real=True); return {e:v for e,v in x.items() if len({k['outlet_id'] for k in v})>=2}
ev=L(new); evo=L(old); print('same claims under old and new loader', ev==evo, 'events',len(ev),'certainties',{k['certainty'] for v in ev.values() for k in v})
runs=[]
for r in range(12):
    t=time.time(); x,o=fit(ev,new,r); tr=np.array(x['ll_trace']); runs.append(x)
    print(r,x['status'],x['iterations'],'LL',round(x['log_likelihood'],2),'peak of trace',round(tr.max(),2),'at',int(tr.argmax()),'drops',int((np.diff(tr)<-1e-9).sum()),'mean rel',round(((x['sens']+x['spec'])/2).mean(),3),'pi',round(float(x['pi']),3),round(time.time()-t,2),'s')
b=max(runs[:5],key=lambda x:x['log_likelihood']); a=runs[0]
s=lambda x:np.array([x['posteriors'][e][1]>.5 for e in ev]); rel=lambda x:(x['sens']+x['spec'])/2
print('states changed best-of-5 vs first',int((s(a)!=s(b)).sum()),'max |rel change|',abs(rel(a)-rel(b)).max(),'mean',abs(rel(a)-rel(b)).mean())
from scipy.stats import spearmanr
print('spearman all outlets',spearmanr(rel(a),rel(b))[0])
n=np.zeros(len(o)); ix={x:i for i,x in enumerate(o)}
for v in ev.values():
    for k in v: n[ix[k['outlet_id']]]+=1
for i in np.argsort(-abs(rel(a)-rel(b)))[:5]: print('outlet',o[i],'claims',int(n[i]),'rel',round(rel(a)[i],3),'->',round(rel(b)[i],3))
