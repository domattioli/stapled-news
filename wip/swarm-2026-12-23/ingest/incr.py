import sqlite3,sys,collections,os
import stapled; print(os.path.dirname(stapled.__file__))
from stapled.ingest.dedup import dedup_articles
ref=dict(sqlite3.connect("/tmp/claude-0/s/719612208334/scratchpad/b/dd2.db").execute("select id,dedup_cluster_id from article"))
src=sqlite3.connect("/tmp/claude-0/s/719612208334/scratchpad/b/noidx.db"); rows=src.execute("select id,outlet_id,url,published_at,title,body from article").fetchall()
c=sqlite3.connect(":memory:"); c.execute("create table article(id integer primary key,outlet_id,url,published_at,title,body,dedup_cluster_id integer)")
cuts=["2026-08-01","2026-10-01","2026-11-10","9"]; prev=""
for cut in cuts:
    c.executemany("insert into article values(?,?,?,?,?,?,null)",[r for r in rows if prev<=r[3]<cut]); prev=cut
    print(cut,"minted",dedup_articles(c),"total",c.execute("select count(*) from article").fetchone()[0])
got=dict(c.execute("select id,dedup_cluster_id from article"))
g=collections.defaultdict(set); rg=collections.defaultdict(set)
for i,k in got.items():
    if k is not None: g[k].add(ref[i])
    if ref[i] is not None: rg[ref[i]].add(k)
print("clusters",len(g),"ref",len({v for v in ref.values() if v}),"ids holding >1 story",sum(len(v)>1 for v in g.values()),"stories split over >1 id or unclustered",sum(len(v)>1 for v in rg.values()))
