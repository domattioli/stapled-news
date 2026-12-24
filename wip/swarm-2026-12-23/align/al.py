import os,sys,time,resource,inspect,shutil,numpy as np
S=os.environ["S"]
import stapled.align.cluster as cl
from stapled.db import connect
kw={}
if sys.argv[1]!="default": kw["max_claims"]=int(sys.argv[1])
if len(sys.argv)>2:
    src=inspect.getsource(cl.align).replace("min(10, len(claim_ids) - 1)",f"min({sys.argv[2]}, len(claim_ids) - 1)"); exec(src,cl.__dict__)
p=f"{S}/c/al_{os.getpid()}.db"; shutil.copy(S+"/c/ext2.db",p); c=connect(p); c.execute("PRAGMA synchronous=OFF")
t=time.time(); r=cl.align(c,**kw)
sizes=[x[0] for x in c.execute("select count(*) from claim where event_id is not null group by event_id order by 1 desc")]
mx=c.execute("select max(id),count(distinct event_id) from claim where event_id is not null").fetchone()[:]
o5=c.execute("select count(*) from (select 1 from claim c join article a on a.id=c.article_id where event_id is not null group by event_id having count(distinct outlet_id)>=5)").fetchone()[0]
split=c.execute("select count(*) from (select title from claim c join article a on a.id=c.article_id where event_id is not null group by title having count(distinct event_id)>1)").fetchone()[0]
print(sys.argv[1:],r,f"{time.time()-t:.1f}s rss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024}MB max_aligned_claim_id={mx} top={sizes[:4]} ev5={o5} identical_titles_split={split}",flush=True)
c.close(); os.remove(p)
