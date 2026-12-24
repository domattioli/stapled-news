"""A and D loaded without streaming, B (copy of A) and C (copy of D) streamed, A near D: smallest case, then the dedup command."""
import sqlite3
import stapled.ingest.dedup as D
from stapled.ingest.stream import dedup_new_articles
H={'A':0,'D':0b111111,'B':1<<63,'C':0b111111|1<<62}
D._simhash=lambda b:H[b]
c=sqlite3.connect(':memory:'); c.executescript("CREATE TABLE article(id INTEGER PRIMARY KEY, body TEXT, dedup_cluster_id INTEGER); CREATE TABLE simhash_bucket(band INTEGER, bucketkey TEXT, article_id INTEGER, PRIMARY KEY(band,bucketkey,article_id));")
c.executemany("insert into article(body) values(?)",[('A',),('D',)]); show=lambda:dict(c.execute("select body,dedup_cluster_id from article"))
q=[c.execute("insert into article(body) values(?)",(x,)).lastrowid for x in 'BC']
print('A-D',D._hamming_distance(H['A'],H['D']),'B-C',D._hamming_distance(H['B'],H['C'])); dedup_new_articles(c,q); print('after stream',show()); D.dedup_articles(c); print('after dedup command',show())
