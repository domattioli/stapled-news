"""Random bridge graphs: one batch run == several batch runs == streaming, any order. Also idempotent."""
import random,sqlite3,sys,tempfile,os
import stapled.ingest.dedup as D
from stapled.ingest.stream import dedup_new_articles
from stapled.db import connect
H={}
D._simhash=lambda b:H[b]
def rnd_hash(rng,centres):
    h=rng.choice(centres)
    for _ in range(rng.randint(0,7)): h^=1<<rng.randrange(64)
    return h
def fresh(n):
    c=sqlite3.connect(':memory:'); c.executescript("CREATE TABLE article(id INTEGER PRIMARY KEY, body TEXT, dedup_cluster_id INTEGER); CREATE TABLE simhash_bucket(band INTEGER, bucketkey TEXT, article_id INTEGER, PRIMARY KEY(band,bucketkey,article_id));"); return c
def part(c):
    g={}
    for i,b,k in c.execute("select id,body,dedup_cluster_id from article"): g.setdefault(('s',i) if k is None else ('c',k),set()).add(b)
    return frozenset(map(frozenset,g.values()))
def truth(names):
    p={x:x for x in names}
    def f(x):
        while p[x]!=x: x=p[x]
        return x
    for i,a in enumerate(names):
        for b in names[:i]:
            if any(D._get_band_bits(H[a],k)==D._get_band_bits(H[b],k) for k in range(4)) and D._hamming_distance(H[a],H[b])<=6: p[f(a)]=f(b)
    g={}
    for x in names: g.setdefault(f(x),set()).add(x)
    return frozenset(map(frozenset,g.values()))
def ins(c,names): return [c.execute("insert into article(body) values(?)",(x,)).lastrowid for x in names]
bad={k:0 for k in ('batch','multi','stream','multi_again','stream_again','count','preload_then_stream','preload_stream_batch','old_buckets')}; ex={}
N=int(sys.argv[1])
for s in range(N):
    rng=random.Random(s); H.clear(); cs=[rng.getrandbits(64) for _ in range(rng.randint(1,3))]
    names=[f'a{i}' for i in range(rng.randint(2,30))]
    for x in names: H[x]=rnd_hash(rng,cs)
    T=truth(names); k=rng.randint(1,6)
    cuts=sorted(rng.sample(range(len(names)+1),min(k,len(names)+1))); ch=[names[a:b] for a,b in zip([0]+cuts,cuts+[len(names)])]
    c=fresh(0); ins(c,names); n=D.dedup_articles(c); 
    if part(c)!=T: bad['batch']+=1
    if n!=sum(len(g)>1 for g in T): bad['count']+=1
    c=fresh(0); o=names[:]; rng.shuffle(o)
    pos=0
    for g in ch: ins(c,o[pos:pos+len(g)]); pos+=len(g); D.dedup_articles(c)
    if part(c)!=T: bad['multi']+=1
    b=part(c); ids=c.execute("select id,dedup_cluster_id from article").fetchall(); D.dedup_articles(c)
    if ids!=c.execute("select id,dedup_cluster_id from article").fetchall(): bad['multi_again']+=1
    c=fresh(0); pos=0; allids=[]
    for g in ch: q=ins(c,o[pos:pos+len(g)]); pos+=len(g); rng.shuffle(q); dedup_new_articles(c,q); allids+=q
    if part(c)!=T: bad['stream']+=1
    ids=c.execute("select id,dedup_cluster_id from article").fetchall(); rng.shuffle(allids); dedup_new_articles(c,allids)
    if ids!=c.execute("select id,dedup_cluster_id from article").fetchall(): bad['stream_again']+=1
    # half loaded by a loader that does not dedup, rest streamed, then the dedup command
    c=fresh(0); h=len(o)//2; ins(c,o[:h]); q=ins(c,o[h:]); 
    if q: dedup_new_articles(c,q)
    if part(c)!=T: bad['preload_then_stream']+=1
    D.dedup_articles(c)
    if part(c)!=T: bad['preload_stream_batch']+=1; ex.setdefault('preload',s)
    # database streamed by the old code: buckets filled, no cluster ids
    c=fresh(0); q0=ins(c,o[:h])
    for i in q0:
        x=c.execute("select body from article where id=?",(i,)).fetchone()[0]
        for band in range(4): c.execute("insert into simhash_bucket values(?,?,?)",(band,D._get_band_bits(H[x],band),i))
    q=ins(c,o[h:])
    if q: dedup_new_articles(c,q)
    D.dedup_articles(c)
    if part(c)!=T: bad['old_buckets']+=1
print(N,'random graphs; mismatches:',bad,ex)
