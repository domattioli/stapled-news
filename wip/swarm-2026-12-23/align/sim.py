import inspect,sqlite3,sys
import stapled.align.embed_align as ea
from stapled.db import _apply_migrations
src=inspect.getsource(ea.realign_all).replace("                cosine_sim = float(sims[offset])\n","                cosine_sim = float(sims[offset]); print(round(cosine_sim,3),claim_texts[i],'|',claim_texts[j])\n")
ns=dict(ea.__dict__); exec(src,ns)
def go(t,**k):
    c=sqlite3.connect(":memory:"); _apply_migrations(c)
    for i,x in enumerate(t):
        c.execute("insert into outlet(name) values(?)",(str(i),)); c.execute("insert into article(outlet_id,url,title) values(?,?,?)",(i+1,str(i),x)); c.execute("insert into claim(article_id) values(?)",(i+1,))
    print(ns["realign_all"](c,**k),[r[0] for r in c.execute("select event_id from claim")])
d=[*[f"Clinton topic{i} remark{i}" for i in range(3)],*[f"Sanders subject{i} speech{i}" for i in range(3)]]
for s in ["{} visits flooded farm","{} vetoes bill"]:
    d=[*[f"Hillary Clinton topic{i} remark{i}" for i in range(3)],*[f"Bernie Sanders subject{i} speech{i}" for i in range(3)]]
    go([s.format("Hillary Clinton"),s.format("Bernie Sanders"),*d],max_block_size=3)
