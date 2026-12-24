import sys,time,resource,shutil,random,os
from stapled.db import connect
from stapled.ingest.dedup import dedup_articles
from stapled.ingest.stream import dedup_new_articles
mode=sys.argv[1]; src=sys.argv[2]; dst=sys.argv[3]
if not os.path.exists(dst): shutil.copy(src,dst); os.chmod(dst,0o644)
t=time.time(); c=connect(dst); print('connect+migrate %.1f s'%(time.time()-t))
def st():
    r=c.execute("select count(distinct dedup_cluster_id),count(dedup_cluster_id) from article").fetchone(); return tuple(r)
c.execute("update article set dedup_cluster_id=NULL"); c.execute("delete from simhash_bucket"); c.commit()
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
if mode=='batch':
    for k in range(3):
        t=time.time(); n=dedup_articles(c); print('run',k,'created',n,'clusters,articles',st(),'%.1f s peak %.0f MB'%(time.time()-t,rss()),flush=True)
else:
    bs=int(mode); ids=[r[0] for r in c.execute("select id from article")]; random.Random(0).shuffle(ids); lim=int(sys.argv[4]) if len(sys.argv)>4 else 10**9
    if lim<len(ids):
        keep=ids[:lim]
        # only lim articles exist
        c.execute("pragma foreign_keys=off"); c.execute("create temp table k(id integer primary key)"); c.executemany("insert into k values(?)",[(i,) for i in keep]); c.execute("delete from article where id not in (select id from k)"); c.commit(); ids=keep
    T=time.time(); last=T; 
    for j in range(0,len(ids),bs):
        t=time.time(); dedup_new_articles(c,ids[j:j+bs]); d=time.time()-t
        if (j//bs)%max(1,(len(ids)//bs)//6)==0: print('batch',j//bs,'%.2f s'%d,flush=True)
    print('stream',bs,st(),'%.1f s peak %.0f MB'%(time.time()-T,rss()))
