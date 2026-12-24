import sys; sys.path[:0]=['/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, sqlite3, time, collections, resource, os
from stapled.db import connect
which,N,B,st=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4])
p={'dev':sim.S+'/dev/align_dev.py','pr':sim.S+'/pr/align_pr.py','mine':'src/stapled/infer/align_incremental.py'}[which]
if not os.path.exists(p) and which!='mine': p='/tmp/claude-0/s/719612208334/scratchpad/A'+p.split('scratchpad')[-1]
m=sim.load(p,which)
src=sqlite3.connect(sim.S+'/db/al.db')
rows=src.execute("SELECT c.actor,c.action,c.object,a.title,a.outlet_id FROM claim c JOIN article a ON a.id=c.article_id ORDER BY a.published_at,c.id LIMIT ? OFFSET ?",(N,st)).fetchall()
c=connect(':memory:'); 
for o in {r[4] for r in rows}: c.execute("INSERT INTO outlet(id,name) VALUES(?,?)",(o,f'o{o}'))
ids=[]
for i,r in enumerate(rows):
    a=c.execute("INSERT INTO article(outlet_id,url,title) VALUES(?,?,?)",(r[4],f'u{i}',r[3])).lastrowid
    ids.append(c.execute("INSERT INTO claim(article_id,actor,action,object) VALUES(?,?,?,?)",(a,*r[:3])).lastrowid)
t=time.time(); ev=0; al=0
for i in range(0,N,B):
    r=m.align_incremental(c,ids[i:i+B]); ev+=r['events_created']; al+=r['claims_aligned']
sizes=sorted((x[0] for x in c.execute("select count(*) from claim group by event_id")),reverse=True)
true=c.execute("select count(*) from event").fetchone()[0]
js=c.execute("select sum(length(vec_json)) from event_centroid").fetchone()[0]
print(which,'N',N,'batch',B,'reported created',ev,'real events',true,'multi-claim events',sum(s>1 for s in sizes),'claims in them',sum(s for s in sizes if s>1),'largest',sizes[:3],'s',round(time.time()-t,1),'peak MB',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024,'centroid json MB',round(js/1e6,1))
