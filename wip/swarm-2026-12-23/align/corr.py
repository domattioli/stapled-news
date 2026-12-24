"""Compare corroboration labels on a real window: dedup (base code) + realign (base), then old vs new label."""
import os,sqlite3,importlib.util,time
S=os.environ["S"]
from stapled.db import _apply_migrations
from stapled.ingest.dedup import dedup_articles
from stapled.align.embed_align import realign_all
from stapled.gates import corroboration_label as old
c=sqlite3.connect(":memory:"); c.row_factory=sqlite3.Row; _apply_migrations(c)
c.execute(f"ATTACH '{S}/c/ext2.db' AS b"); c.execute("INSERT INTO outlet SELECT * FROM b.outlet")
c.execute("INSERT INTO article SELECT * FROM b.article WHERE published_at>='2026-11-10' AND published_at<'2026-11-14'")
c.execute("INSERT INTO claim SELECT * FROM b.claim WHERE article_id IN (SELECT id FROM main.article)"); c.commit()
c.execute("CREATE INDEX i1 ON claim(event_id)")
t=time.time(); print("clusters",dedup_articles(c),time.time()-t); print(realign_all(c,max_block_size=300))
from collections import Counter
def new(c,e):
    r=c.execute("SELECT COUNT(DISTINCT a.outlet_id),COUNT(DISTINCT CASE WHEN a.dedup_cluster_id IS NOT NULL THEN 'c'||a.dedup_cluster_id ELSE 'a'||a.id END) FROM claim c JOIN article a ON a.id=c.article_id WHERE event_id=?",(e,)).fetchone()
    return "triangulated" if r[0]>=2 and r[1]>=2 else "uncorroborated"
k=Counter()
for (e,) in c.execute("select id from event").fetchall(): 
    m=c.execute("select count(distinct outlet_id) from claim c join article a on a.id=c.article_id where event_id=?",(e,)).fetchone()[0]
    k[(old(c,e),new(c,e),"multi" if m>1 else "single")]+=1
for x,y in k.items(): print("old,new,outlets:",x,y)
