import sys, random, tempfile, os
from stapled.db import connect
from stapled.ingest.dedup import dedup_articles, _simhash, _hamming_distance
from stapled.ingest.stream import dedup_new_articles
import stapled; print("CODE", os.path.dirname(stapled.__file__))
def db():
    c=connect(tempfile.mkdtemp()+"/t.db"); c.execute("INSERT INTO outlet(name) VALUES('o')"); return c
n=[0]
def add(c,body):
    n[0]+=1
    return c.execute("INSERT INTO article(outlet_id,url,title,body) VALUES(1,?,?,?)",(f"u{n[0]}","t",body)).lastrowid
def ids(c): return {r[0]:r[1] for r in c.execute("select id,dedup_cluster_id from article")}
A="senate passes sweeping budget bill after marathon overnight session in washington"
B="governor signs new water rights compact with three neighboring western states today"
# bug1
c=db(); a=[add(c,A),add(c,A)]; dedup_articles(c); b=[add(c,B),add(c,B)]; dedup_articles(c); print("bug1 ids",ids(c))
# bug2 lone copy
c=db(); add(c,A);add(c,A); dedup_articles(c); add(c,A); dedup_articles(c); print("bug2 lone",ids(c))
c=db(); add(c,A);add(c,A); dedup_articles(c); add(c,A); add(c,A); dedup_articles(c); print("bug2 pair",ids(c))
# streaming inert
c=db(); x=[add(c,A),add(c,A),add(c,B)]; dedup_new_articles(c,x); print("bug3 stream",ids(c))
