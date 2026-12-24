import tempfile, stapled, os
from stapled.db import connect
import stapled.ingest.dedup as D
from stapled.ingest.stream import dedup_new_articles
from stapled.ingest.dedup import dedup_articles
print(os.path.dirname(stapled.__file__))
D._simhash=lambda b:int(b,16)
def db():
    c=connect(tempfile.mkdtemp()+"/t.db"); c.execute("INSERT INTO outlet(name) VALUES('o')"); return c
n=[0]
def add(c,*bs):
    r=[]
    for b in bs:
        n[0]+=1; r.append(c.execute("INSERT INTO article(outlet_id,url,title,body) VALUES(1,?,?,?)",(f"u{n[0]}","t",b)).lastrowid)
    return r
ids=lambda c:{r[0]:r[1] for r in c.execute("select id,dedup_cluster_id from article")}
c=db(); a=add(c,"0","0"); dedup_articles(c); b=add(c,"0"); dedup_new_articles(c,b); print("batch then stream, expect one cluster",ids(c))
c=db(); a=add(c,"0","0"); dedup_new_articles(c,a); dedup_new_articles(c,a); print("rerun",ids(c))
# clustered article passed again together with a new near copy
c=db(); a=add(c,"0","0"); dedup_articles(c); b=add(c,"1"); dedup_new_articles(c,a[:1]+b); print("partial re-pass, expect one cluster",ids(c))
import sqlite3
c=db(); c.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,999); a=add(c,*["%x"%(i*0x1000100010001) for i in range(1200)])
try: dedup_new_articles(c,a); print("1200 ids ok")
except Exception as e: print("1200 ids:",type(e).__name__,e)
