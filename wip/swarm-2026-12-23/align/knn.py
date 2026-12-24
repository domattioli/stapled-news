# identical / near-identical story of m copies with varied tails: does k=10 split a >10 clique?
import sqlite3
from stapled.db import _apply_migrations
from stapled.align.cluster import align
c=sqlite3.connect(":memory:"); _apply_migrations(c)
rows=["Senate passes sweeping budget bill after marathon session"]*30+["Senate passes sweeping budget bill after marathon weekend session"]*2+["Senate passes sweeping budget measure after marathon session"]*15
for i,t in enumerate(rows):
    c.execute("insert into outlet(name) values(?)",(str(i),)); c.execute("insert into article(outlet_id,url,title) values(?,?,?)",(i+1,str(i),t)); c.execute("insert into claim(article_id) values(?)",(i+1,))
print(align(c), sorted(r[0] for r in c.execute("select count(*) from claim group by event_id")))
