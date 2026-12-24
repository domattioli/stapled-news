import sys,time,resource,sqlite3
from stapled.analyze.consensus_distance import validate_planted
c=sqlite3.connect('file:/tmp/claude-0/s/719612208334/scratchpad/db/base_loaded.db?mode=ro&immutable=1',uri=True)
T=[r[0] for r in c.execute("select title from article where title is not null limit 26800")]
a=[{"title":t,"event_id":1 if i<25578 else 2+(i-25578)//100,"distance":0.8} for i,t in enumerate(T)]
ev=[{"event_id":e,"consensus_headline":next(x["title"] for x in a if x["event_id"]==e)} for e in sorted({x["event_id"] for x in a})]
b=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024; t=time.time(); r=validate_planted({"articles":a,"events":ev})
print(r,'%.1f s peak %.0f MB (before call %.0f)'%(time.time()-t,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,b))
