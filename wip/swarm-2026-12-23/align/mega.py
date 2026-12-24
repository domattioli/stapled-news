"""Usage: mega.py DAYS_OR_N maxblock label ; instruments realign_all from PYTHONPATH."""
import os,sys,time,inspect,sqlite3,resource,numpy as np
S=os.environ["S"]
import stapled.align.embed_align as ea
start,end,cap=sys.argv[1],sys.argv[2],int(sys.argv[3]); lab=sys.argv[4]
thr=float(sys.argv[5]) if len(sys.argv)>5 else 0.5
src=inspect.getsource(ea.realign_all)
assert "merge_edges.append((i, j))" in src
src=src.replace("merge_edges.append((i, j))","merge_edges.append((i, j)); SIMS.append(cosine_sim)")
ns=dict(ea.__dict__); ns["SIMS"]=[]; 
src=src.replace("    merge_edges = []\n","    merge_edges = []\n    INFO['pairs']=len(candidate_pairs)\n    INFO['tblock']=time.time()\n")
ns["INFO"]={}; ns["time"]=time
exec(src,ns)
p=f"{S}/c/mega_{lab}_{os.getpid()}.db"
c=sqlite3.connect(p); c.row_factory=sqlite3.Row
from stapled.db import _apply_migrations; _apply_migrations(c)
c.execute("ATTACH ? AS b",(f"file:{S}/c/ext2.db",)) if False else c.execute(f"ATTACH '{S}/c/ext2.db' AS b")
c.execute("INSERT INTO outlet SELECT * FROM b.outlet")
c.execute("INSERT INTO article SELECT * FROM b.article WHERE published_at>=? AND published_at<?",(start,end))
c.execute("INSERT INTO claim SELECT * FROM b.claim WHERE article_id IN (SELECT id FROM main.article)")
c.commit()
t=time.time(); st=ns["realign_all"](c,similarity_threshold=thr,max_block_size=cap); el=time.time()-t
sims=np.array(ns["SIMS"])
sizes=[r[0] for r in c.execute("select count(distinct article_id) from claim group by event_id order by 1 desc")]
n=sum(sizes); multi=[r[0] for r in c.execute("select n from (select count(*) n,count(distinct a.outlet_id) o from claim c join article a on a.id=c.article_id group by event_id) where o>=5 order by 1 desc")]
print(f"{lab} [{start},{end}) cap={cap} thr={thr} n={n} pairs={ns['INFO']['pairs']} t_block={ns['INFO']['tblock']-t:.1f}s total={el:.1f}s rss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024}MB merges={len(sims)} below0.5={(sims<0.5).mean():.3f} largest={sizes[0]} share_all={sizes[0]/n:.3f} share_of_5outlet_events={multi[0]/sum(multi):.3f} top5={sizes[:5]} events={len(sizes)} events_5outlets={len(multi)}",flush=True)
g=c.execute("select title,count(*) n,count(distinct event_id) e from claim c join article a on a.id=c.article_id group by lower(title) having n>1").fetchall()
sp=[(r[1],r[2],r[0]) for r in g if r[2]>1]; print("   identical-title groups",len(g),"split over >1 event",len(sp),"extra singletons",sum(x[1]-1 for x in sp),sorted(sp,reverse=True)[:3],flush=True)
noent=sum(1 for r in c.execute("select actor,title from claim c join article a on a.id=c.article_id") if not ea._extract_entities(" ".join(x for x in (r[0] or "",r[1] or "") if x))); print("   entity-less claims",noent)
c.close(); os.remove(p)
