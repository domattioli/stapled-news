import sqlite3,random,shutil,time
p="/tmp/claude-0/s/719612208334/scratchpad/b/noidx.db"; c=sqlite3.connect(p)
if c.execute("select count(*) from event").fetchone()[0]==0:
    rnd=random.Random(0); n=c.execute("select max(id) from claim").fetchone()[0]
    c.executemany("insert into event(id,label) values(?,?)",[(i,"e%d"%i) for i in range(1,30001)])
    c.executemany("update claim set event_id=? where id=?",[(rnd.randint(1,30000),i) for i in range(1,n+1) if rnd.random()<.6]); c.commit()
c.close(); q=p.replace("noidx","withidx"); shutil.copy(p,q)
from stapled.db import connect
connect(q).close()
Q={
"align_limit":"""SELECT c.id, c.actor, c.action, c.object, a.title, a.outlet_id FROM claim c JOIN article a ON c.article_id = a.id WHERE c.event_id IS NULL AND a.corpus_id IS NULL LIMIT 20000""",
"em_real":"""SELECT c.event_id, a.outlet_id, c.action, c.certainty, c.id FROM claim c JOIN article a ON c.article_id = a.id WHERE a.corpus_id IS NULL AND c.event_id IS NOT NULL ORDER BY c.event_id""",
"em_syn":"""SELECT c.event_id, a.outlet_id, c.id FROM claim c JOIN article a ON c.article_id = a.id WHERE a.corpus_id = 1 ORDER BY c.event_id""",
"embed":"SELECT c.id FROM claim c JOIN article a ON c.article_id = a.id ORDER BY c.id",
"cd_events":"""SELECT c.event_id FROM claim c JOIN article a ON c.article_id = a.id WHERE c.event_id IS NOT NULL GROUP BY c.event_id HAVING COUNT(DISTINCT a.outlet_id) >= 3 ORDER BY c.event_id""",
"cd_articles":"""SELECT DISTINCT a.id, o.name, a.title FROM claim c JOIN article a ON c.article_id = a.id JOIN outlet o ON a.outlet_id = o.id WHERE c.event_id = 77 ORDER BY a.id""",
"online":"""SELECT e.id, json_group_array(json_object('outlet_id', a.outlet_id,'v',a.id)) FROM event e JOIN claim c ON e.id = c.event_id JOIN article a ON c.article_id = a.id WHERE e.id IN (1,2,3,4,5,99,1200) GROUP BY e.id""",
"gate":"SELECT COUNT(DISTINCT COALESCE(a.dedup_cluster_id, a.outlet_id)) FROM claim c JOIN article a ON c.article_id = a.id WHERE c.event_id = 77",
"extract":"SELECT DISTINCT a.id, a.title, a.body FROM article a LEFT JOIN claim c ON a.id = c.article_id WHERE c.id IS NULL ORDER BY a.id",
"framing_all":"SELECT DISTINCT a.id, a.body FROM article a JOIN claim c ON a.id = c.article_id WHERE c.hedging = 'none' OR c.certainty = 0.5",
"framing_one":"SELECT id, actor, action, object FROM claim WHERE article_id = 90000",
"url":"SELECT id FROM article WHERE url = 'x'",
"multi":"SELECT COUNT(DISTINCT e.id) FROM event e WHERE (SELECT COUNT(DISTINCT outlet_id) FROM claim c JOIN article a ON c.article_id = a.id WHERE c.event_id = e.id) >= 2 AND e.id<200",
"e5":"SELECT c.event_id,a.outlet_id,c.id FROM claim c JOIN article a ON c.article_id = a.id WHERE c.event_id IS NOT NULL",
"dedup_upd":"SELECT id FROM article WHERE dedup_cluster_id = 5",
}
a=sqlite3.connect(p); b=sqlite3.connect(q)
for k,s in Q.items():
    r=[]
    for d in (a,b):
        t=time.time(); rows=d.execute(s).fetchall(); r.append((rows,time.time()-t," | ".join(x[3] for x in d.execute("EXPLAIN QUERY PLAN "+s))))
    print(k,"SAME_ORDER" if r[0][0]==r[1][0] else ("same_set" if sorted(map(str,r[0][0]))==sorted(map(str,r[1][0])) else "DIFFERENT"),len(r[0][0]),"%.3fs -> %.3fs"%(r[0][1],r[1][1])); print("   ",r[0][2],"\n    ",r[1][2])
