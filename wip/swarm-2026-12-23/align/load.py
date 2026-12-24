import os,time,sys
S=os.environ["S"]
from stapled.db import connect
from stapled.ingest.us_headlines import load_us_headlines
p=S+"/c/loaded.db"
c=connect(p); c.execute("CREATE INDEX tmp_url ON article(url)")
t=time.time(); print(load_us_headlines(c,S+"/corpus/headlines-2026-11-18.csv.gz")); print(time.time()-t)
c.execute("DROP INDEX tmp_url"); c.commit(); c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
print(c.execute("select count(*),count(distinct article_id) from claim").fetchone()[:])
