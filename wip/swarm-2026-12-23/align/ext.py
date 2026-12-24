import os,time,json
S=os.environ["S"]
from stapled.db import connect
from stapled.extract.claims import extract_all_unextracted
from stapled.extract.framing import update_all_framing
c=connect(S+"/c/ext2.db"); c.execute("CREATE INDEX tmp_c ON claim(article_id)")
c.execute("PRAGMA synchronous=OFF")
t=time.time(); print(extract_all_unextracted(c), update_all_framing(c), time.time()-t)
t=time.time(); print("second pass", update_all_framing(c), time.time()-t)
c.execute("DROP INDEX tmp_c"); c.commit(); c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
for q in ["select hedging,certainty,count(*) from claim group by 1,2","select attribution,count(*) from claim group by 1","select valence,count(*) from claim group by 1","select action,count(*) from claim group by 1","select min(published_at),max(published_at) from article"]:
    print([tuple(r) for r in c.execute(q)])
