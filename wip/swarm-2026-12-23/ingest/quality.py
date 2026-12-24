import sqlite3,os,random,collections,numpy as np,time
from sklearn.feature_extraction.text import CountVectorizer
from stapled.ingest.dedup import dedup_articles,_simhash,_normalize_text
c=sqlite3.connect(os.environ["S"]+"/b/ent.db")
if not c.execute("select max(dedup_cluster_id) from article").fetchone()[0]: print("clusters",dedup_articles(c))
R=c.execute("select a.id,a.body,a.dedup_cluster_id,o.name from article a join outlet o on o.id=a.outlet_id order by a.id").fetchall()
T=[_normalize_text(r[1]) for r in R]; W=[set(t.split()) for t in T]; C=[r[2] for r in R]
jac=lambda i,j: len(W[i]&W[j])/max(1,len(W[i]|W[j]))
cl=collections.defaultdict(list)
for i,k in enumerate(C):
    if k is not None: cl[k].append(i)
rng=random.Random(0)
print("articles",len(R),"clustered",sum(map(len,cl.values())),"clusters",len(cl),"largest",sorted(map(len,cl.values()))[-3:])
b=collections.Counter(); ex=[]
for k,v in cl.items():
    j=min(jac(v[0],x) for x in v[1:]); b["exact" if all(T[x]==T[v[0]] for x in v) else ">=.8" if j>=.8 else ">=.5" if j>=.5 else "<.5"]+=1
    if j<.5: ex.append([R[x][1][:80] for x in v[:3]])
print("cluster: min word overlap to first member",b); print("examples <.5",rng.sample(ex,min(5,len(ex))))
# misses: sample, compare to every article
V=CountVectorizer(binary=True,token_pattern=r"\S+"); X=V.fit_transform(T).astype(np.float32); n=np.asarray(X.sum(1)).ravel()
s=rng.sample([i for i in range(len(R)) if len(W[i])>=5],6000)
D=(X[s]@X.T).tocsr()
near=0;found=0;byband=collections.defaultdict(lambda:[0,0]); miss=[]
for q,i in enumerate(s):
    lo,hi=D.indptr[q],D.indptr[q+1]; J=D.indices[lo:hi]; v=D.data[lo:hi]; jj=v/(n[i]+n[J]-v)
    for j,x in zip(J,jj):
        if j==i or x<.6: continue
        k="identical" if T[i]==T[j] else ".9-1" if x>=.9 else ".8-.9" if x>=.8 else ".7-.8" if x>=.7 else ".6-.7"
        ok=C[i] is not None and C[i]==C[j]; byband[k][0]+=1; byband[k][1]+=ok
        if not ok and x>=.8: miss.append((R[i][1][:90],R[j][1][:90],R[i][3],R[j][3]))
for k,(a,o) in sorted(byband.items()): print(k,"pairs",a,"same cluster",o,f"{o/a:.1%}")
q=len([1 for i in s])
print("miss examples"); [print("  ",m) for m in rng.sample(miss,min(8,len(miss)))]
