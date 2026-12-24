import sys; sys.path[:0]=['/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, sqlite3, time, numpy as np, collections
from sklearn.feature_extraction.text import TfidfVectorizer
import scipy.sparse as sp
c=sqlite3.connect(sim.S+'/db/al.db')
rows=c.execute("SELECT c.id,c.actor,c.action,c.object,a.title,a.outlet_id,substr(a.published_at,1,10),c.event_id FROM claim c JOIN article a ON a.id=c.article_id ORDER BY a.published_at,c.id").fetchall()
print(rows[0]); print(rows[5000])
def text(r): return " ".join(p.lower() for p in (r[1],r[2],r[3],r[4]) if p)
N=12000; B=1500; st=40000; R=rows[st:st+N]; T=[text(r) for r in R]
day=np.array([np.datetime64(r[6]) for r in R]).astype('datetime64[D]').astype(int); print('days',day.min()-day.max(), len(set(T)),'distinct texts')
tf=TfidfVectorizer(max_features=5000,stop_words='english',ngram_range=(1,2)); tf.fit(T[:B]); X=tf.transform(T).tocsr(); print('zero vectors',(X.getnnz(1)==0).sum(),'nnz/row',X.nnz/N)
G=(X@X.T).tocsr()
def seq(mode,th=.55):
    ev=np.full(N,-1); n=[]; u2=[]; k=0; founder=[]
    for i in range(N):
        a,b=G.indptr[i],G.indptr[i+1]; j=G.indices[a:b]; w=G.data[a:b]; m=j<i; j=j[m]; w=w[m]
        if mode=='leader':
            m=isf[j] if k else np.zeros(len(j),bool); j=j[m]; w=w[m]
        best=-1;bs=0
        if len(j):
            e=ev[j]; ue,inv=np.unique(e,return_inverse=True); s=np.bincount(inv,w)
            if mode=='cos': sc=s/np.sqrt(np.array(u2)[ue]) if False else s/U2[ue]**.5
            elif mode=='avg': sc=s/NN[ue]
            else: sc=s
            q=int(np.argmax(sc)); bs=sc[q]; best=ue[q]; dot=s[q]
        if bs>=th: ev[i]=best; NN[best]+=1; U2[best]+=2*dot+1; isf[i]=False
        else: ev[i]=k; NN[k]=1; U2[k]=1; isf[i]=True; k+=1
    return ev
def rep(nm,ev):
    c=collections.Counter(ev.tolist()); sizes=sorted(c.values(),reverse=True); multi=[e for e,q in c.items() if q>=2]
    P=0;near=0;simsum=0
    mem=collections.defaultdict(list)
    for i,e in enumerate(ev): mem[e].append(i)
    for e in multi:
        m=np.array(mem[e]); 
        if len(m)>1500: m=m[:1500]
        d=np.abs(day[m][:,None]-day[m][None]); iu=np.triu_indices(len(m),1); P+=len(iu[0]); near+=(d[iu]<=3).sum(); simsum+=G[m][:,m].toarray()[iu].sum()
    print(f"{nm:8s} events {len(c)} multi {len(multi)} claims in multi {sum(q for q in sizes if q>1)} largest {sizes[:6]} pairs {P} within 3 days {near/max(P,1):.3f} mean pair sim {simsum/max(P,1):.3f}")
    return ev
for mode in ('leader','cos','avg'):
    NN=np.zeros(N); U2=np.zeros(N); isf=np.zeros(N,bool); t=time.time(); ev=rep(mode,seq(mode)); print('   s',round(time.time()-t,1))
from scipy.sparse.csgraph import connected_components
A=G.copy(); A.data=(A.data>=.55).astype(float); A.eliminate_zeros(); rep('single',connected_components(A)[1])
g=np.random.default_rng(0); p=g.integers(0,N,(200000,2)); print('random pairs within 3 days',(np.abs(day[p[:,0]]-day[p[:,1]])<=3).mean())
