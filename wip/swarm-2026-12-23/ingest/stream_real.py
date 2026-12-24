import sqlite3,time,random,collections
from stapled.db import connect
from stapled.ingest.stream import dedup_new_articles
ref=dict(map(tuple,sqlite3.connect("/tmp/claude-0/s/719612208334/scratchpad/b/dd2.db").execute("select id,dedup_cluster_id from article")))
import shutil; shutil.copy("/tmp/claude-0/s/719612208334/scratchpad/b/noidx.db","/tmp/claude-0/s/719612208334/scratchpad/b/sr.db"); c=connect("/tmp/claude-0/s/719612208334/scratchpad/b/sr.db")
rows=[tuple(r) for r in c.execute("select id,outlet_id,url,published_at,title,body from article")]
c.execute("pragma foreign_keys=off"); c.execute("delete from article"); c.commit()
random.Random(1).shuffle(rows); t=time.time()
for i in range(0,len(rows),10000):
    b=rows[i:i+10000]; c.executemany("insert into article(id,outlet_id,url,published_at,title,body) values(?,?,?,?,?,?)",b); t1=time.time(); dedup_new_articles(c,[r[0] for r in b]); print(i,round(time.time()-t1,1),end=" ",flush=True)
got=dict(map(tuple,c.execute("select id,dedup_cluster_id from article")))
def part(m):
    g=collections.defaultdict(set)
    for i,k in m.items():
        if k is not None: g[k].add(i)
    return {frozenset(x) for x in g.values()}
print("\nequal partition:",part(ref)==part(got),len(part(got)),round(time.time()-t,1),"s")
